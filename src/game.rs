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

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn repetition_keeps_only_a_legal_en_passant_right() {
        let pinned = Board::from_fen("7k/8/8/r4pPK/8/8/8/8 w - f6 0 1").unwrap();
        let no_right = Board::from_fen("7k/8/8/r4pPK/8/8/8/8 w - - 6 1").unwrap();
        assert!(pinned.same_position(&no_right));
        let capture = Board::from_fen("7k/8/8/5pPK/8/8/8/8 w - f6 0 1").unwrap();
        let no_capture = Board::from_fen("7k/8/8/5pPK/8/8/8/8 w - - 0 1").unwrap();
        assert!(!capture.same_position(&no_capture));
    }
    #[test]
    fn possible_mate_matters_even_when_it_cannot_be_forced() {
        let knights = Board::from_fen("7k/8/8/8/8/8/NN6/K7 w - - 0 1").unwrap();
        assert!(!knights.dead_material());
        let bishops = Board::from_fen("7k/8/8/8/4b3/8/2B5/K7 w - - 0 1").unwrap();
        assert!(bishops.dead_material());
    }
}
