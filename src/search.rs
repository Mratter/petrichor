use crate::{
    board::{Board, Move},
    eval::{Acc, Network},
    game::drawn,
};
use std::{
    sync::atomic::{AtomicBool, Ordering},
    time::{Duration, Instant},
};

pub const MATE: i32 = 30000;
pub struct Limits {
    pub nodes: u64,
    pub depth: u8,
    pub time: Option<Duration>,
    pub quiescence: bool,
    pub roots: Option<Vec<String>>,
}
impl Default for Limits {
    fn default() -> Self {
        Self {
            nodes: u64::MAX,
            depth: 96,
            time: None,
            quiescence: false,
            roots: None,
        }
    }
}
#[derive(Clone, Copy, Default)]
pub struct ResultLine {
    pub best: Option<Move>,
    pub score: i32,
    pub nodes: u64,
    pub depth: u8,
}

struct Tree<'a> {
    net: Option<&'a Network>,
    nodes: u64,
    limits: &'a Limits,
    stop: &'a AtomicBool,
    ponder: &'a AtomicBool,
    clock: Option<Instant>,
    horizon: u8,
    history: Vec<Board>,
}
impl Tree<'_> {
    fn visit(&mut self) -> Option<()> {
        if !self.ponder.load(Ordering::Relaxed) {
            let clock = self.clock.get_or_insert_with(Instant::now);
            if self.limits.time.is_some_and(|t| clock.elapsed() >= t) {
                return None;
            }
        }
        if self.nodes >= self.limits.nodes || self.stop.load(Ordering::Relaxed) {
            return None;
        }
        self.nodes += 1;
        Some(())
    }
    fn score(
        &mut self,
        b: Board,
        a: Acc,
        depth: u8,
        ply: u8,
        mut alpha: i32,
        beta: i32,
    ) -> Option<i32> {
        self.visit()?;
        let check = b.in_check();
        let stand = if depth == 0 {
            a.score(self.net, b.side)
        } else {
            0
        };
        let leaf = depth == 0;
        let static_leaf = leaf && (!self.limits.quiescence || ply >= self.horizon + 5);
        let captures_only = leaf && !check;
        // A stand-pat cutoff still needs a legal move to exclude stalemate.
        if static_leaf || captures_only && stand >= beta {
            return Some(if !b.generate(false, |_, _| true) {
                if check { -MATE + i32::from(ply) } else { 0 }
            } else if drawn(&b, &self.history) {
                0
            } else {
                stand
            });
        }
        let mut moves = Vec::with_capacity(if captures_only { 8 } else { 40 });
        b.generate(captures_only, |m, child| {
            moves.push((m, child));
            false
        });
        if moves.is_empty() && (!captures_only || !b.generate(false, |_, _| true)) {
            return Some(if b.in_check() {
                -MATE + i32::from(ply)
            } else {
                0
            });
        }
        if drawn(&b, &self.history) {
            return Some(0);
        }
        let mut best = -MATE;
        if captures_only {
            best = stand;
            alpha = alpha.max(stand);
        }
        order(&b, &mut moves, None);
        self.history.push(b);
        for (m, child) in moves {
            let v = -self.score(
                child,
                a.after(self.net, &b, m, &child),
                depth.saturating_sub(1),
                ply + 1,
                -beta,
                -alpha,
            )?;
            best = best.max(v);
            alpha = alpha.max(v);
            if alpha >= beta {
                break;
            }
        }
        self.history.pop();
        Some(best)
    }
}
fn order(board: &Board, moves: &mut [(Move, Board)], preferred: Option<Move>) {
    moves.sort_by_key(|(m, _)| {
        let capture = board.at(m.to).abs() as i32;
        -(if Some(*m) == preferred { 1000 } else { 0 }
            + i32::from(m.promotion) * 32
            + if capture > 0 {
                capture * 16 - i32::from(board.at(m.from).abs())
            } else {
                0
            })
    });
}
pub fn search(
    b: Board,
    history: &[Board],
    net: Option<&Network>,
    limits: &Limits,
    stop: &AtomicBool,
    ponder: &AtomicBool,
    mut info: impl FnMut(ResultLine),
) -> ResultLine {
    let mut tree = Tree {
        net,
        nodes: 0,
        limits,
        stop,
        ponder,
        clock: None,
        horizon: 0,
        history: history.to_vec(),
    };
    let mut moves = b.moves();
    if let Some(allowed) = &limits.roots {
        moves.retain(|(m, _)| allowed.contains(&m.to_string()));
    }
    let a = Acc::new(&b, net);
    let mut last = ResultLine {
        best: moves.first().map(|p| p.0),
        score: a.score(net, b.side),
        ..Default::default()
    };
    if moves.is_empty() {
        last.score = if b.in_check() { -MATE } else { 0 };
        return last;
    }
    if drawn(&b, history) {
        last.score = 0;
        return last;
    }
    tree.history.push(b);
    'iterations: for depth in 1..=limits.depth {
        tree.horizon = depth;
        if tree.visit().is_none() {
            break;
        }
        order(&b, &mut moves, last.best);
        let mut value = -MATE;
        let mut best = None;
        for &(m, child) in &moves {
            let Some(v) = tree.score(
                child,
                a.after(net, &b, m, &child),
                depth.saturating_sub(1),
                1,
                -MATE,
                -value,
            ) else {
                break 'iterations;
            };
            if -v > value {
                value = -v;
                best = Some(m);
            }
        }
        last = ResultLine {
            best,
            score: value,
            depth,
            nodes: tree.nodes,
        };
        info(last);
        if value.abs() >= MATE - i32::from(depth) {
            break;
        }
    }
    last.nodes = tree.nodes;
    last
}
