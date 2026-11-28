// Alpha-beta search for the bitboard engine.
//
// Every enhancement over plain iterative-deepening alpha-beta with a capture
// search has its own bit in `Limits::features`, so that each one can be
// switched on alone and accepted or rejected by a sequential test.
use crate::nnue::{self, Accumulators, Network};
use crate::position::{Move, MoveList, Position, KING, PAWN, SEE_VALUE};
use std::sync::Arc;
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::time::{Duration, Instant};

pub const TT: u32 = 1; // transposition table: cutoffs and the stored best move first
pub const ORDERING: u32 = 2; // killer moves and history for quiet moves
pub const PVS: u32 = 4; // principal-variation search and aspiration windows
pub const NULL_MOVE: u32 = 8; // null-move pruning
pub const LMR: u32 = 16; // late-move reductions
pub const SEE: u32 = 32; // exchange evaluation: prune and demote losing captures
pub const CHECK_EXT: u32 = 64; // search one ply deeper when in check
pub const PRUNING: u32 = 128; // reverse futility, futility and late-move pruning
pub const ALL: u32 = 255;

pub const INF: i32 = 32000;
pub const MATE: i32 = 31000;
pub const MATE_BOUND: i32 = MATE - 512;
pub const MAX_PLY: usize = 128;

#[derive(Clone)]
pub struct Limits {
    pub depth: i32,
    /// Stop at once after this many nodes.
    pub nodes: u64,
    /// Do not start a new iteration after this many nodes.
    pub soft_nodes: u64,
    pub soft_time: Option<Duration>,
    pub hard_time: Option<Duration>,
    pub features: u32,
    pub root_moves: Option<Vec<Move>>,
}

impl Default for Limits {
    fn default() -> Self {
        Self {
            depth: MAX_PLY as i32 - 8,
            nodes: u64::MAX,
            soft_nodes: u64::MAX,
            soft_time: None,
            hard_time: None,
            features: ALL,
            root_moves: None,
        }
    }
}

#[derive(Clone, Copy, Default)]
struct Entry {
    key: u64,
    best: u16,
    score: i16,
    eval: i16,
    depth: u8,
    // Two bits of bound type, six bits of search generation.
    flags: u8,
}
const EXACT: u8 = 3;
const LOWER: u8 = 2;
const UPPER: u8 = 1;

pub struct Table {
    entries: Vec<Entry>,
    generation: u8,
}

impl Table {
    pub fn new(megabytes: usize) -> Self {
        let count = (megabytes.max(1) << 20) / std::mem::size_of::<Entry>();
        Self {
            entries: vec![Entry::default(); count],
            generation: 0,
        }
    }
    pub fn clear(&mut self) {
        self.entries.fill(Entry::default());
        self.generation = 0;
    }
    fn index(&self, key: u64) -> usize {
        ((u128::from(key) * self.entries.len() as u128) >> 64) as usize
    }
    fn probe(&self, key: u64) -> Option<Entry> {
        let e = self.entries[self.index(key)];
        (e.key == key && e.flags != 0).then_some(e)
    }
    fn store(&mut self, key: u64, best: Move, score: i32, eval: i32, depth: i32, bound: u8) {
        let generation = self.generation;
        let i = self.index(key);
        let old = &mut self.entries[i];
        let same = old.key == key;
        if !same || bound == EXACT || depth + 3 >= i32::from(old.depth) || old.flags >> 2 != generation {
            let best = if best == Move::NONE && same { old.best } else { best.0 };
            *old = Entry {
                key,
                best,
                score: score as i16,
                eval: eval as i16,
                depth: depth.clamp(0, 255) as u8,
                flags: bound | generation << 2,
            };
        }
    }
}

// Mate scores are stored relative to the node, not the root.
fn to_table(score: i32, ply: usize) -> i32 {
    if score >= MATE_BOUND {
        score + ply as i32
    } else if score <= -MATE_BOUND {
        score - ply as i32
    } else {
        score
    }
}
fn from_table(score: i32, ply: usize) -> i32 {
    if score >= MATE_BOUND {
        score - ply as i32
    } else if score <= -MATE_BOUND {
        score + ply as i32
    } else {
        score
    }
}

pub struct Report {
    pub depth: i32,
    pub seldepth: usize,
    pub score: i32,
    pub nodes: u64,
    pub elapsed: Duration,
    pub pv: Vec<Move>,
}

/// Shared with the UCI thread: stop now, or keep pondering (ignore the clock).
/// `origin_ms` moves the clock's start to the moment of a ponder hit.
#[derive(Default)]
pub struct Control {
    pub stop: AtomicBool,
    pub ponder: AtomicBool,
    pub origin_ms: AtomicU64,
}

pub struct Searcher {
    pub table: Table,
    net: Option<Arc<Network>>,
    accs: Option<Accumulators>,
    history: Box<[[[i32; 64]; 64]; 2]>,
    killers: [[Move; 2]; MAX_PLY + 1],
    evals: [i32; MAX_PLY + 1],
    pv: Box<[[Move; MAX_PLY + 1]; MAX_PLY + 1]>,
    pv_len: [usize; MAX_PLY + 1],
    hashes: Vec<u64>,
    reductions: [[i32; 64]; 64],
    pub nodes: u64,
    seldepth: usize,
    features: u32,
    limits: Limits,
    start: Instant,
    stopped: bool,
    control: Option<Arc<Control>>,
}

impl Searcher {
    pub fn new(net: Option<Arc<Network>>, hash_mb: usize) -> Self {
        let mut reductions = [[0; 64]; 64];
        for (d, row) in reductions.iter_mut().enumerate().skip(1) {
            for (n, r) in row.iter_mut().enumerate().skip(1) {
                *r = (0.75 + (d as f64).ln() * (n as f64).ln() / 2.25) as i32;
            }
        }
        Self {
            table: Table::new(hash_mb),
            accs: net.as_deref().map(|n| Accumulators::new(n, MAX_PLY + 2)),
            net,
            history: Box::new([[[0; 64]; 64]; 2]),
            killers: [[Move::NONE; 2]; MAX_PLY + 1],
            evals: [0; MAX_PLY + 1],
            pv: Box::new([[Move::NONE; MAX_PLY + 1]; MAX_PLY + 1]),
            pv_len: [0; MAX_PLY + 1],
            hashes: Vec::new(),
            reductions,
            nodes: 0,
            seldepth: 0,
            features: ALL,
            limits: Limits::default(),
            start: Instant::now(),
            stopped: false,
            control: None,
        }
    }

    pub fn new_game(&mut self) {
        self.table.clear();
        for side in self.history.iter_mut() {
            for row in side.iter_mut() {
                row.fill(0);
            }
        }
    }

    fn on(&self, feature: u32) -> bool {
        self.features & feature != 0
    }

    fn evaluate(&self, pos: &Position, ply: usize) -> i32 {
        match (&self.net, &self.accs) {
            (Some(net), Some(accs)) => accs.evaluate(net, pos, ply),
            _ => nnue::material(pos),
        }
    }

    fn push(&mut self, pos: &Position, m: Move, ply: usize) {
        self.hashes.push(pos.hash);
        if let (Some(net), Some(accs)) = (self.net.as_deref(), self.accs.as_mut()) {
            if m == Move::NONE {
                accs.copy_up(ply);
            } else {
                accs.update(net, pos, m, ply);
            }
        }
    }

    fn pop(&mut self) {
        self.hashes.pop();
    }

    fn check_limits(&mut self) {
        if self.nodes >= self.limits.nodes {
            self.stopped = true;
        }
        if self.nodes & 1023 == 0 {
            if self.control.as_ref().is_some_and(|c| c.stop.load(Ordering::Relaxed))
                || self.limits.hard_time.is_some_and(|t| self.clock_expired(t))
            {
                self.stopped = true;
            }
        }
    }

    fn clock_expired(&self, limit: Duration) -> bool {
        match &self.control {
            Some(c) if c.ponder.load(Ordering::Relaxed) => false,
            Some(c) => {
                let origin = Duration::from_millis(c.origin_ms.load(Ordering::Relaxed));
                self.start.elapsed().saturating_sub(origin) >= limit
            }
            None => self.start.elapsed() >= limit,
        }
    }

    fn is_draw(&self, pos: &Position) -> bool {
        if pos.halfmove >= 100 || pos.insufficient_material() {
            return true;
        }
        let n = self.hashes.len();
        let back = (pos.halfmove as usize).min(n);
        (4..=back).step_by(2).any(|k| self.hashes[n - k] == pos.hash)
    }

    /// Search one position. Returns the result of the deepest completed iteration.
    pub fn search(
        &mut self,
        pos: &Position,
        game: &[u64],
        limits: Limits,
        control: Option<Arc<Control>>,
        mut info: impl FnMut(&Report),
    ) -> (Move, Report) {
        self.start = Instant::now();
        self.features = limits.features;
        self.limits = limits;
        self.control = control;
        self.stopped = false;
        self.nodes = 0;
        self.hashes.clear();
        self.hashes.extend_from_slice(game);
        self.table.generation = (self.table.generation + 1) & 63;
        self.killers = [[Move::NONE; 2]; MAX_PLY + 1];
        if let (Some(net), Some(accs)) = (self.net.as_deref(), self.accs.as_mut()) {
            accs.refresh(net, pos, 0);
        }
        let mut legal: Vec<Move> = pos.legal_moves().into_iter().map(|(m, _)| m).collect();
        if let Some(allowed) = &self.limits.root_moves {
            legal.retain(|m| allowed.contains(m));
        }
        let mut best = legal.first().copied().unwrap_or(Move::NONE);
        let mut report = Report {
            depth: 0,
            seldepth: 0,
            score: self.evaluate(pos, 0),
            nodes: 0,
            elapsed: Duration::ZERO,
            pv: vec![best],
        };
        if legal.len() <= 1 && self.limits.root_moves.is_none() && !legal.is_empty() {
            // One legal reply: a shallow search still gives a score to report.
            self.limits.depth = self.limits.depth.min(4);
        }
        if legal.is_empty() {
            report.score = if pos.in_check() { -MATE } else { 0 };
            return (best, report);
        }
        // The game is already drawn by rule: the third occurrence of this
        // position, the fifty-move rule, or no mating material.
        let earlier = game.iter().filter(|&&h| h == pos.hash).count();
        if earlier >= 2 || pos.halfmove >= 100 || pos.insufficient_material() {
            report.score = 0;
            return (best, report);
        }
        let mut score = 0;
        for depth in 1..=self.limits.depth {
            self.seldepth = 0;
            let mut delta = 25;
            let (mut alpha, mut beta) = if self.on(PVS) && depth >= 4 {
                ((score - delta).max(-INF), (score + delta).min(INF))
            } else {
                (-INF, INF)
            };
            loop {
                let value = self.negamax(pos, depth, alpha, beta, 0, false);
                if self.stopped {
                    break;
                }
                if value <= alpha {
                    beta = (alpha + beta) / 2;
                    alpha = (value - delta).max(-INF);
                } else if value >= beta {
                    beta = (value + delta).min(INF);
                } else {
                    score = value;
                    break;
                }
                delta += delta / 2;
                if delta > 1000 {
                    alpha = -INF;
                    beta = INF;
                }
            }
            // A partly searched iteration still yields a move that beat the
            // previous best at this depth, which the PV array holds.
            if self.pv_len[0] > 0 && self.pv[0][0] != Move::NONE && legal.contains(&self.pv[0][0]) {
                best = self.pv[0][0];
            }
            if self.stopped {
                break;
            }
            report = Report {
                depth,
                seldepth: self.seldepth,
                score,
                nodes: self.nodes,
                elapsed: self.start.elapsed(),
                pv: self.pv[0][..self.pv_len[0]].to_vec(),
            };
            info(&report);
            if self.nodes >= self.limits.soft_nodes
                || self.limits.soft_time.is_some_and(|t| self.clock_expired(t))
                || (score.abs() >= MATE_BOUND && depth > 8 && MATE - score.abs() < depth)
            {
                break;
            }
        }
        report.nodes = self.nodes;
        report.elapsed = self.start.elapsed();
        (best, report)
    }

    fn negamax(&mut self, pos: &Position, mut depth: i32, mut alpha: i32, mut beta: i32, ply: usize, cut_null: bool) -> i32 {
        self.pv_len[ply] = 0;
        if self.stopped {
            return 0;
        }
        let in_check = pos.in_check();
        if self.on(CHECK_EXT) && in_check && ply < MAX_PLY / 2 {
            depth += 1;
        }
        if depth <= 0 {
            return self.quiescence(pos, alpha, beta, ply);
        }
        self.nodes += 1;
        self.check_limits();
        if self.stopped {
            return 0;
        }
        let root = ply == 0;
        let pv_node = beta - alpha > 1;
        if !root {
            if self.is_draw(pos) {
                return 0;
            }
            if ply >= MAX_PLY {
                return self.evaluate(pos, ply);
            }
            // Mate-distance pruning: no line from here beats a shorter mate.
            alpha = alpha.max(-MATE + ply as i32);
            beta = beta.min(MATE - ply as i32 - 1);
            if alpha >= beta {
                return alpha;
            }
        }
        let entry = if self.on(TT) { self.table.probe(pos.hash) } else { None };
        let mut hash_move = Move::NONE;
        if let Some(e) = entry {
            hash_move = Move(e.best);
            let score = from_table(i32::from(e.score), ply);
            let bound = e.flags & 3;
            if !pv_node
                && i32::from(e.depth) >= depth
                && (bound == EXACT || (bound == LOWER && score >= beta) || (bound == UPPER && score <= alpha))
            {
                return score;
            }
        }
        let eval = if in_check {
            -INF
        } else if let Some(e) = entry {
            i32::from(e.eval)
        } else {
            self.evaluate(pos, ply)
        };
        self.evals[ply] = eval;
        let improving = !in_check && ply >= 2 && eval > self.evals[ply - 2];

        if !pv_node && !in_check {
            // Reverse futility: far above beta at low depth, assume the cutoff.
            if self.on(PRUNING) && depth <= 7 && beta.abs() < MATE_BOUND
                && eval - 75 * (depth - i32::from(improving)) >= beta
            {
                return eval;
            }
            // Null move: let the opponent move twice. If we still beat beta,
            // a real move almost certainly does too. Not with only pawns,
            // where passing can be the best move (zugzwang).
            let pieces = pos.colors[pos.side] & !pos.pieces[PAWN] & !pos.pieces[KING];
            if self.on(NULL_MOVE) && cut_null && depth >= 3 && eval >= beta && pieces != 0 && beta.abs() < MATE_BOUND {
                let r = 3 + depth / 4 + ((eval - beta) / 200).min(3);
                let child = pos.make_null();
                self.push(pos, Move::NONE, ply);
                let score = -self.negamax(&child, depth - 1 - r, -beta, -beta + 1, ply + 1, false);
                self.pop();
                if self.stopped {
                    return 0;
                }
                if score >= beta {
                    return if score >= MATE_BOUND { beta } else { score };
                }
            }
        }

        let mut list = MoveList::new();
        pos.generate(&mut list, false);
        let mut scores = [0i32; 256];
        for i in 0..list.len {
            scores[i] = self.order_score(pos, list.moves[i], hash_move, ply);
        }
        let original_alpha = alpha;
        let mut best = -INF;
        let mut best_move = Move::NONE;
        let mut searched = 0;
        let mut quiets_tried: [Move; 64] = [Move::NONE; 64];
        let mut quiet_count = 0;
        for i in 0..list.len {
            // Selection sort: bring the best remaining move forward.
            let mut top = i;
            for j in i + 1..list.len {
                if scores[j] > scores[top] {
                    top = j;
                }
            }
            list.moves.swap(i, top);
            scores.swap(i, top);
            let m = list.moves[i];
            if root && self.limits.root_moves.as_ref().is_some_and(|r| !r.contains(&m)) {
                continue;
            }
            let quiet = !pos.is_noisy(m);
            if self.on(PRUNING) && !root && !in_check && best > -MATE_BOUND && quiet {
                // Late-move pruning and futility pruning of quiet moves.
                if depth <= 6 && quiet_count >= (3 + depth * depth) as usize / if improving { 1 } else { 2 } {
                    continue;
                }
                if depth <= 6 && eval + 100 + 90 * depth <= alpha {
                    continue;
                }
            }
            let child = pos.make(m);
            if !child.legal_after() {
                continue;
            }
            searched += 1;
            if quiet && quiet_count < 64 {
                quiets_tried[quiet_count] = m;
                quiet_count += 1;
            }
            self.push(pos, m, ply);
            let new_depth = depth - 1;
            let mut score;
            if searched == 1 {
                score = -self.negamax(&child, new_depth, -beta, -alpha, ply + 1, true);
            } else {
                let mut r = 0;
                if self.on(LMR) && depth >= 3 && searched > 1 + usize::from(pv_node) && (quiet || scores[i] < 0) {
                    r = self.reductions[(depth as usize).min(63)][searched.min(63)];
                    r -= i32::from(pv_node);
                    r -= i32::from(child.in_check());
                    r += i32::from(!improving);
                    if quiet {
                        r -= self.history[pos.side][m.from()][m.to()] / 8192;
                    }
                    r = r.clamp(0, new_depth - 1);
                }
                if self.on(PVS) {
                    score = -self.negamax(&child, new_depth - r, -alpha - 1, -alpha, ply + 1, true);
                    if score > alpha && r > 0 {
                        score = -self.negamax(&child, new_depth, -alpha - 1, -alpha, ply + 1, true);
                    }
                    if score > alpha && score < beta {
                        score = -self.negamax(&child, new_depth, -beta, -alpha, ply + 1, true);
                    }
                } else {
                    score = -self.negamax(&child, new_depth - r, -beta, -alpha, ply + 1, true);
                    if score > alpha && r > 0 {
                        score = -self.negamax(&child, new_depth, -beta, -alpha, ply + 1, true);
                    }
                }
            }
            self.pop();
            if self.stopped {
                return 0;
            }
            if score > best {
                best = score;
                if score > alpha {
                    alpha = score;
                    best_move = m;
                    self.pv[ply][0] = m;
                    let child_len = self.pv_len[ply + 1];
                    for k in 0..child_len {
                        self.pv[ply][k + 1] = self.pv[ply + 1][k];
                    }
                    self.pv_len[ply] = child_len + 1;
                    if alpha >= beta {
                        if quiet && self.on(ORDERING) {
                            self.reward(pos, m, &quiets_tried[..quiet_count], depth, ply);
                        }
                        break;
                    }
                }
            }
        }
        if searched == 0 {
            if self.limits.root_moves.is_some() && root {
                return 0;
            }
            return if in_check { -MATE + ply as i32 } else { 0 };
        }
        if self.on(TT) {
            let bound = if best >= beta {
                LOWER
            } else if alpha > original_alpha {
                EXACT
            } else {
                UPPER
            };
            let stored_eval = if in_check { 0 } else { eval };
            self.table.store(pos.hash, best_move, to_table(best, ply), stored_eval, depth, bound);
        }
        best
    }

    fn reward(&mut self, pos: &Position, m: Move, tried: &[Move], depth: i32, ply: usize) {
        let killers = &mut self.killers[ply];
        if killers[0] != m {
            killers[1] = killers[0];
            killers[0] = m;
        }
        let bonus = (depth * depth).min(1200);
        let side = pos.side;
        for &q in tried {
            let delta = if q == m { bonus } else { -bonus };
            let h = &mut self.history[side][q.from()][q.to()];
            // Gravity keeps values within +-16384 and lets old knowledge fade.
            *h += 32 * delta - *h * (32 * delta).abs() / 16384;
        }
    }

    fn order_score(&self, pos: &Position, m: Move, hash_move: Move, ply: usize) -> i32 {
        if m == hash_move {
            return 30_000_000;
        }
        if pos.is_noisy(m) {
            let victim = if pos.is_capture(m) { SEE_VALUE[pos.captured_kind(m)] } else { 0 };
            let promo = if m.promotion().is_some() { 800 } else { 0 };
            let mvv_lva = 10 * (victim + promo) - SEE_VALUE[pos.moved_kind(m)] / 10;
            let good = !self.on(SEE) || pos.see_ge(m, 0);
            return if good { 20_000_000 + mvv_lva } else { -20_000_000 + mvv_lva };
        }
        if !self.on(ORDERING) {
            return 0;
        }
        if self.killers[ply][0] == m {
            10_000_000
        } else if self.killers[ply][1] == m {
            9_000_000
        } else {
            self.history[pos.side][m.from()][m.to()]
        }
    }

    fn quiescence(&mut self, pos: &Position, mut alpha: i32, beta: i32, ply: usize) -> i32 {
        if self.stopped {
            return 0;
        }
        self.nodes += 1;
        self.check_limits();
        if self.stopped {
            return 0;
        }
        self.pv_len[ply] = 0;
        self.seldepth = self.seldepth.max(ply);
        if ply >= MAX_PLY {
            return self.evaluate(pos, ply);
        }
        if pos.insufficient_material() {
            return 0;
        }
        let in_check = pos.in_check();
        let entry = if self.on(TT) { self.table.probe(pos.hash) } else { None };
        if let Some(e) = entry {
            let score = from_table(i32::from(e.score), ply);
            let bound = e.flags & 3;
            if bound == EXACT || (bound == LOWER && score >= beta) || (bound == UPPER && score <= alpha) {
                return score;
            }
        }
        let mut best = -INF;
        if !in_check {
            best = match entry {
                Some(e) => i32::from(e.eval),
                None => self.evaluate(pos, ply),
            };
            if best >= beta {
                return best;
            }
            alpha = alpha.max(best);
        }
        let mut list = MoveList::new();
        // In check, every evasion is searched, so mates are seen here too.
        pos.generate(&mut list, !in_check);
        let mut scores = [0i32; 256];
        for i in 0..list.len {
            scores[i] = self.order_score(pos, list.moves[i], Move::NONE, ply);
        }
        let mut any = false;
        for i in 0..list.len {
            let mut top = i;
            for j in i + 1..list.len {
                if scores[j] > scores[top] {
                    top = j;
                }
            }
            list.moves.swap(i, top);
            scores.swap(i, top);
            let m = list.moves[i];
            if !in_check && self.on(SEE) && !pos.see_ge(m, 0) {
                continue;
            }
            let child = pos.make(m);
            if !child.legal_after() {
                continue;
            }
            any = true;
            self.push(pos, m, ply);
            let score = -self.quiescence(&child, -beta, -alpha, ply + 1);
            self.pop();
            if self.stopped {
                return 0;
            }
            if score > best {
                best = score;
                if score > alpha {
                    alpha = score;
                    if alpha >= beta {
                        break;
                    }
                }
            }
        }
        if in_check && !any {
            return -MATE + ply as i32;
        }
        best
    }
}
