use crate::{
    board::Board,
    eval::Network,
    game::{START, drawn, squares},
    search::{Limits, search},
};
use std::sync::atomic::AtomicBool;

// SplitMix64. The driver assigns a different seed to every completed game.
struct Random(u64);
impl Random {
    fn next(&mut self) -> u64 {
        self.0 = self.0.wrapping_add(0x9e3779b97f4a7c15);
        let mut z = self.0;
        z = (z ^ (z >> 30)).wrapping_mul(0xbf58476d1ce4e5b9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94d049bb133111eb);
        z ^ (z >> 31)
    }
}
pub fn features(b: &Board) -> Vec<u16> {
    squares()
        .filter_map(|sq| {
            let p = b.at(sq);
            (p != 0).then(|| {
                (u16::from(p < 0) * 6 + u16::from(p.unsigned_abs()) - 1) * 64
                    + u16::from(sq / 16 * 8 + sq % 16)
            })
        })
        .collect()
}
pub fn game(seed: u64, nodes: u64, net: Option<&Network>, quiescence: bool) {
    let mut b = Board::from_fen(START).unwrap();
    let mut history = Vec::new();
    let mut rng = Random(seed);
    let off = AtomicBool::new(false);
    let limits = Limits {
        nodes,
        quiescence,
        ..Default::default()
    };
    let opening = 4 + rng.next() % 9;
    let phase = rng.next() % 4;
    for ply in 0..=320 {
        let moves = b.moves();
        let terminal = if moves.is_empty() {
            Some(if b.in_check() {
                (-b.side, "mate")
            } else {
                (0, "stalemate")
            })
        } else if drawn(&b, &history) {
            Some((0, "draw-rule"))
        } else if ply == 320 {
            Some((0, "truncated"))
        } else {
            None
        };
        if let Some((result, reason)) = terminal {
            println!("end {result} {reason}");
            return;
        }
        let explore = ply < opening || rng.next() % 32 == 0;
        let chosen = if explore {
            moves[(rng.next() % moves.len() as u64) as usize].0
        } else {
            let line = search(b, &history, net, &limits, &off, &off, |_| {});
            if ply % 4 == phase && line.depth > 0 {
                let row = features(&b)
                    .iter()
                    .map(u16::to_string)
                    .collect::<Vec<_>>()
                    .join(",");
                println!("sample {} {} {row}", ply, line.score * i32::from(b.side));
            }
            line.best.unwrap()
        };
        println!("move {chosen}");
        history.push(b);
        b = moves.into_iter().find(|p| p.0 == chosen).unwrap().1;
    }
}
