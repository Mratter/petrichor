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
    pub roots: Option<Vec<String>>,
}
impl Default for Limits {
    fn default() -> Self {
        Self {
            nodes: u64::MAX,
            depth: 96,
            time: None,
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
        let mut moves = b.moves();
        if moves.is_empty() {
            return Some(if b.in_check() {
                -MATE + i32::from(ply)
            } else {
                0
            });
        }
        if drawn(&b, &self.history) {
            return Some(0);
        }
        if depth == 0 {
            return Some(a.score(self.net, b.side));
        }
        order(&b, &mut moves, None);
        self.history.push(b);
        let mut best = -MATE;
        for (m, child) in moves {
            let v = -self.score(
                child,
                a.after(self.net, &b, m, &child),
                depth - 1,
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
                depth - 1,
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
