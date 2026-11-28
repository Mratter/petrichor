// The learned evaluation: an "efficiently updatable" network.
//
// Input: 768 binary features per point of view, one per (piece relative to
// the viewer, square seen from the viewer's side). Each view sums the weight
// rows of its active features into a hidden vector, the "accumulator". A move
// changes at most four features, so the accumulator of a child position is
// its parent's plus or minus a few rows, instead of a full recomputation.
//
// Output: square each clipped hidden value (SCReLU), take a dot product with
// one of eight output rows chosen by how many pieces are on the board, and
// scale to centipawns. Weights are integers: hidden values carry a factor
// QA, output weights a factor QB.
use crate::position::{KING, Move, NO_PIECE, PAWN, Position, ROOK, WHITE, CASTLE, EN_PASSANT, piece};
use std::path::Path;

pub const QA: i32 = 255;
pub const QB: i32 = 64;
pub const SCALE: i32 = 400;
pub const BUCKETS: usize = 8;
pub const MAGIC: &[u8; 8] = b"CHESSN02";

pub struct Network {
    pub hidden: usize,
    feature_weights: Vec<i16>,
    feature_bias: Vec<i16>,
    output_weights: Vec<i16>,
    output_bias: Vec<i32>,
}

pub fn feature(view: usize, pc: u8, sq: usize) -> usize {
    let color = pc as usize / 6;
    let kind = pc as usize % 6;
    let relative = usize::from(color != view) * 6 + kind;
    let square = if view == WHITE { sq } else { sq ^ 56 };
    relative * 64 + square
}

pub fn bucket(pos: &Position) -> usize {
    (pos.occupied().count_ones() as usize - 2) / 4
}

impl Network {
    pub fn load(path: &Path) -> Result<Self, String> {
        Self::from_bytes(&std::fs::read(path).map_err(|e| format!("{}: {e}", path.display()))?)
    }

    pub fn from_bytes(bytes: &[u8]) -> Result<Self, String> {
        if bytes.len() < 16 || &bytes[..8] != MAGIC {
            return Err("not a CHESSN02 network".into());
        }
        let word = |i: usize| u32::from_le_bytes(bytes[i..i + 4].try_into().unwrap()) as usize;
        let hidden = word(8);
        if word(12) != BUCKETS || hidden == 0 || hidden % 16 != 0 {
            return Err("unsupported network shape".into());
        }
        let sizes = [768 * hidden, hidden, BUCKETS * 2 * hidden];
        let expected = 16 + 2 * sizes.iter().sum::<usize>() + 4 * BUCKETS;
        if bytes.len() != expected {
            return Err(format!("network has {} bytes, expected {expected}", bytes.len()));
        }
        let mut at = 16;
        let mut read16 = |n: usize| -> Vec<i16> {
            let v = bytes[at..at + 2 * n]
                .chunks_exact(2)
                .map(|c| i16::from_le_bytes([c[0], c[1]]))
                .collect();
            at += 2 * n;
            v
        };
        let feature_weights = read16(sizes[0]);
        let feature_bias = read16(sizes[1]);
        let output_weights = read16(sizes[2]);
        let output_bias = bytes[at..]
            .chunks_exact(4)
            .map(|c| i32::from_le_bytes(c.try_into().unwrap()))
            .collect();
        Ok(Self {
            hidden,
            feature_weights,
            feature_bias,
            output_weights,
            output_bias,
        })
    }

    fn row(&self, index: usize) -> &[i16] {
        &self.feature_weights[index * self.hidden..(index + 1) * self.hidden]
    }

    /// Evaluate from the side to move, given both views' accumulators.
    pub fn output(&self, ours: &[i16], theirs: &[i16], bucket: usize) -> i32 {
        let h = self.hidden;
        let w = &self.output_weights[bucket * 2 * h..(bucket + 1) * 2 * h];
        let mut sum: i64 = 0;
        for (acc, w) in [(ours, &w[..h]), (theirs, &w[h..])] {
            // Partial sums of 64 terms fit in 32 bits: 64 * 255 * 255 * 127.
            for (a, w) in acc.chunks_exact(64).zip(w.chunks_exact(64)) {
                let mut part: i32 = 0;
                for (&x, &y) in a.iter().zip(w) {
                    let c = i32::from(x).clamp(0, QA);
                    part += c * i32::from(y) * c;
                }
                sum += i64::from(part);
            }
        }
        let value = (sum / i64::from(QA) + i64::from(self.output_bias[bucket])) * i64::from(SCALE)
            / i64::from(QA * QB);
        value.clamp(-20000, 20000) as i32
    }
}

/// A stack of accumulators, one pair per search ply, in a flat buffer.
pub struct Accumulators {
    hidden: usize,
    data: Vec<i16>,
}

impl Accumulators {
    pub fn new(net: &Network, plies: usize) -> Self {
        Self {
            hidden: net.hidden,
            data: vec![0; plies * 2 * net.hidden],
        }
    }

    fn slot(&mut self, ply: usize) -> &mut [i16] {
        let size = 2 * self.hidden;
        &mut self.data[ply * size..(ply + 1) * size]
    }

    pub fn refresh(&mut self, net: &Network, pos: &Position, ply: usize) {
        let h = self.hidden;
        let slot = self.slot(ply);
        slot[..h].copy_from_slice(&net.feature_bias);
        slot[h..].copy_from_slice(&net.feature_bias);
        for sq in 0..64 {
            let pc = pos.board[sq];
            if pc != NO_PIECE {
                for view in 0..2 {
                    let row = net.row(feature(view, pc, sq));
                    for (a, w) in slot[view * h..(view + 1) * h].iter_mut().zip(row) {
                        *a += w;
                    }
                }
            }
        }
    }

    /// Fill ply + 1 from ply, for the move `m` played in `pos`.
    pub fn update(&mut self, net: &Network, pos: &Position, m: Move, ply: usize) {
        let mut added: [(u8, usize); 2] = [(0, 0); 2];
        let mut removed: [(u8, usize); 2] = [(0, 0); 2];
        let (mut na, mut nr) = (0, 0);
        let us = pos.side;
        let moving = pos.board[m.from()];
        removed[nr] = (moving, m.from());
        nr += 1;
        added[na] = (m.promotion().map_or(moving, |k| piece(us, k)), m.to());
        na += 1;
        if m.flag() == EN_PASSANT {
            removed[nr] = (piece(us ^ 1, PAWN), m.to() ^ 8);
            nr += 1;
        } else if pos.board[m.to()] != NO_PIECE {
            removed[nr] = (pos.board[m.to()], m.to());
            nr += 1;
        } else if m.flag() == CASTLE {
            let (from, to) = match m.to() {
                6 => (7, 5),
                2 => (0, 3),
                62 => (63, 61),
                _ => (56, 59),
            };
            removed[nr] = (piece(us, ROOK), from);
            nr += 1;
            added[na] = (piece(us, ROOK), to);
            na += 1;
        }
        debug_assert!(moving as usize % 6 != KING || m.flag() != EN_PASSANT);
        let h = self.hidden;
        let size = 2 * h;
        let (before, after) = self.data.split_at_mut((ply + 1) * size);
        let parent = &before[ply * size..];
        let child = &mut after[..size];
        for view in 0..2 {
            let range = view * h..(view + 1) * h;
            let (src, dst) = (&parent[range.clone()], &mut child[range]);
            let add0 = net.row(feature(view, added[0].0, added[0].1));
            let sub0 = net.row(feature(view, removed[0].0, removed[0].1));
            match (na, nr) {
                (1, 1) => {
                    for i in 0..h {
                        dst[i] = src[i] + add0[i] - sub0[i];
                    }
                }
                (1, 2) => {
                    let sub1 = net.row(feature(view, removed[1].0, removed[1].1));
                    for i in 0..h {
                        dst[i] = src[i] + add0[i] - sub0[i] - sub1[i];
                    }
                }
                _ => {
                    let add1 = net.row(feature(view, added[1].0, added[1].1));
                    let sub1 = net.row(feature(view, removed[1].0, removed[1].1));
                    for i in 0..h {
                        dst[i] = src[i] + add0[i] + add1[i] - sub0[i] - sub1[i];
                    }
                }
            }
        }
    }

    /// A null move changes no piece: copy the accumulator up one ply.
    pub fn copy_up(&mut self, ply: usize) {
        let size = 2 * self.hidden;
        self.data.copy_within(ply * size..(ply + 1) * size, (ply + 1) * size);
    }

    pub fn evaluate(&self, net: &Network, pos: &Position, ply: usize) -> i32 {
        let h = self.hidden;
        let slot = &self.data[ply * 2 * h..(ply + 1) * 2 * h];
        let (white, black) = slot.split_at(h);
        let (ours, theirs) = if pos.side == WHITE { (white, black) } else { (black, white) };
        net.output(ours, theirs, bucket(pos))
    }
}

/// The hand-written baseline: material only, from the side to move.
pub fn material(pos: &Position) -> i32 {
    const VALUE: [i32; 6] = [100, 320, 330, 500, 900, 0];
    let mut score = 0;
    for kind in 0..6 {
        score += VALUE[kind]
            * (pos.bb(pos.side, kind).count_ones() as i32 - pos.bb(pos.side ^ 1, kind).count_ones() as i32);
    }
    score
}

#[cfg(test)]
mod tests {
    use super::*;

    pub fn test_network(hidden: usize) -> Network {
        let mut bytes = MAGIC.to_vec();
        bytes.extend((hidden as u32).to_le_bytes());
        bytes.extend((BUCKETS as u32).to_le_bytes());
        let total = 768 * hidden + hidden + BUCKETS * 2 * hidden;
        for i in 0..total {
            bytes.extend((((i * 7919) % 401) as i16 - 200).to_le_bytes());
        }
        for b in 0..BUCKETS {
            bytes.extend((b as i32 * 1000 - 3000).to_le_bytes());
        }
        Network::from_bytes(&bytes).unwrap()
    }

    #[test]
    fn incremental_updates_equal_a_full_refresh() {
        let net = test_network(32);
        let mut accs = Accumulators::new(&net, 3);
        let mut fresh = Accumulators::new(&net, 3);
        for fen in [
            crate::position::START,
            "r3k2r/1P6/8/3pP3/8/8/6p1/R3K2R w KQkq d6 0 1",
            "r3k2r/1P6/8/8/8/8/6p1/R3K2R b KQkq - 0 1",
        ] {
            let pos = Position::from_fen(fen).unwrap();
            accs.refresh(&net, &pos, 0);
            for (m, child) in pos.legal_moves() {
                accs.update(&net, &pos, m, 0);
                fresh.refresh(&net, &child, 1);
                assert_eq!(accs.slot(1), fresh.slot(1), "{m}");
                assert_eq!(accs.evaluate(&net, &child, 1), fresh.evaluate(&net, &child, 1));
            }
        }
    }
}
