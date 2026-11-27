use crate::{
    board::{Board, Move},
    game::squares,
};
use std::{fs, path::Path};

pub const WIDTH: usize = 16;
pub const SCALE: i32 = 256;
#[derive(Clone)]
pub struct Network {
    rows: Vec<[i16; WIDTH]>,
    bias: [i16; WIDTH],
    out: [i16; WIDTH],
}
#[derive(Clone, Copy, Default, Debug, PartialEq)]
pub struct Acc {
    hidden: [[i32; WIDTH]; 2],
    material: i32,
}

impl Network {
    pub fn load(path: &Path) -> Result<Self, String> {
        let bytes = fs::read(path).map_err(|e| e.to_string())?;
        Self::from_bytes(&bytes)
    }
    pub fn from_bytes(bytes: &[u8]) -> Result<Self, String> {
        if !bytes.starts_with(b"CHESSN01") || bytes.len() != 8 + (768 + 2) * WIDTH * 2 {
            return Err("invalid network format".into());
        }
        let mut rows: Vec<[i16; WIDTH]> = bytes[8..]
            .chunks_exact(WIDTH * 2)
            .map(|row| std::array::from_fn(|i| i16::from_le_bytes([row[2 * i], row[2 * i + 1]])))
            .collect();
        let out = rows.pop().unwrap();
        let bias = rows.pop().unwrap();
        Ok(Self { rows, bias, out })
    }
}
impl Acc {
    pub fn new(board: &Board, net: Option<&Network>) -> Self {
        let mut acc = Self::default();
        if let Some(n) = net {
            acc.hidden = [n.bias.map(i32::from); 2];
        }
        for sq in squares() {
            acc.add(net, sq, board.at(sq), 1);
        }
        acc
    }
    fn add(&mut self, net: Option<&Network>, sq: u8, piece: i8, sign: i32) {
        if piece == 0 {
            return;
        }
        if let Some(n) = net {
            let square = (sq / 16 * 8 + sq % 16) as usize;
            for (view, h) in self.hidden.iter_mut().enumerate() {
                let ours = (piece > 0) == (view == 0);
                let plane = usize::from(!ours) * 6 + piece.unsigned_abs() as usize - 1;
                let index = plane * 64 + if view == 0 { square } else { square ^ 56 };
                for (v, w) in h.iter_mut().zip(n.rows[index]) {
                    *v += sign * i32::from(w);
                }
            }
        } else {
            self.material += sign
                * i32::from(piece.signum())
                * [0, 100, 320, 330, 500, 900, 0][piece.unsigned_abs() as usize];
        }
    }
    pub fn after(mut self, net: Option<&Network>, before: &Board, m: Move, after: &Board) -> Self {
        let mut change = |sq| {
            self.add(net, sq, before.at(sq), -1);
            self.add(net, sq, after.at(sq), 1);
        };
        change(m.from);
        change(m.to);
        let piece = before.at(m.from).abs();
        if piece == 1 && m.from % 16 != m.to % 16 && before.at(m.to) == 0 {
            change(m.from / 16 * 16 + m.to % 16);
        }
        if piece == 6 && m.from.abs_diff(m.to) == 2 {
            if m.to > m.from {
                change(m.from + 3);
                change(m.from + 1);
            } else {
                change(m.from - 4);
                change(m.from - 1);
            }
        }
        self
    }
    pub fn score(&self, net: Option<&Network>, side: i8) -> i32 {
        let white = if let Some(n) = net {
            let mut sum = 0_i64;
            for i in 0..WIDTH {
                sum += i64::from(
                    self.hidden[0][i].clamp(0, SCALE) - self.hidden[1][i].clamp(0, SCALE),
                ) * i64::from(n.out[i]);
            }
            (400 * sum / i64::from(SCALE * SCALE)).clamp(-20000, 20000) as i32
        } else {
            self.material
        };
        white * i32::from(side)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn updates_equal_full_refresh_for_every_special_move() {
        let n = Network {
            rows: (0..768)
                .map(|r| std::array::from_fn(|i| ((r * 19 + i * 7) % 193) as i16 - 96))
                .collect(),
            bias: [17; WIDTH],
            out: [31; WIDTH],
        };
        for fen in [
            crate::game::START,
            "r3k2r/1P6/8/3pP3/8/8/6p1/R3K2R w KQkq d6 0 1",
            "r3k2r/1P6/8/8/8/8/6p1/R3K2R b KQkq - 0 1",
        ] {
            let board = Board::from_fen(fen).unwrap();
            for net in [None, Some(&n)] {
                let a = Acc::new(&board, net);
                for (m, b) in board.moves() {
                    assert_eq!(a.after(net, &board, m, &b), Acc::new(&b, net));
                }
            }
        }
    }
}
