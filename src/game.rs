use crate::board::{Board, Move};

pub const START: &str = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1";

impl Board {
    pub fn moves(&self) -> Vec<(Move, Board)> {
        let mut moves = Vec::with_capacity(40);
        self.legal_moves(|m, b| moves.push((m, b)));
        moves
    }
    pub fn play(&self, name: &str) -> Result<Board, String> {
        self.moves()
            .into_iter()
            .find(|(m, _)| m.to_string() == name)
            .map(|(_, b)| b)
            .ok_or_else(|| format!("illegal move {name}"))
    }
    pub fn dead_material(&self) -> bool {
        let mut minors = 0;
        let mut knights = 0;
        let mut colors = 0;
        for sq in squares() {
            match self.at(sq).abs() {
                1 | 4 | 5 => return false,
                2 => {
                    minors += 1;
                    knights += 1;
                }
                3 => {
                    minors += 1;
                    colors |= 1 << ((sq / 16 + sq % 16) % 2);
                }
                _ => {}
            }
        }
        minors <= 1 || knights == 0 && colors != 3
    }
}
pub fn squares() -> impl Iterator<Item = u8> {
    (0..8).flat_map(|r| (0..8).map(move |f| r * 16 + f))
}

pub fn drawn(board: &Board, history: &[Board]) -> bool {
    board.halfmoves >= 100
        || board.dead_material()
        || board.halfmoves >= 4
            && history
                .iter()
                .rev()
                .take(board.halfmoves as usize)
                .filter(|b| b.same_position(board))
                .take(2)
                .count()
                == 2
}
