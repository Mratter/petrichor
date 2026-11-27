use crate::{board::Board, game};
use std::io::{self, BufRead};

pub fn frame(board: &Board) -> String {
    game::squares()
        .map(|sq| "kqrbnp.PNBRQK".as_bytes()[(board.at(sq) + 6) as usize] as char)
        .collect()
}

// A third tab-separated field requests board frames at selected plies. The
// training audit decodes those frames independently of the self-play features.
pub fn verify_games() -> Result<(), String> {
    for line in io::stdin().lock().lines() {
        let line = line.map_err(|e| e.to_string())?;
        let mut fields = line.split('\t');
        let mut board = Board::from_fen(fields.next().unwrap())?;
        let moves = fields.next().ok_or("missing move list")?;
        let requested = fields.next();
        if fields.next().is_some() {
            return Err("unexpected trace field".into());
        }
        let mut plies = requested
            .unwrap_or_default()
            .split_whitespace()
            .map(|n| n.parse::<usize>())
            .collect::<Result<Vec<_>, _>>()
            .map_err(|_| "invalid sample ply")?
            .into_iter()
            .peekable();
        let mut history = Vec::new();
        let mut frames = Vec::new();
        for (ply, name) in moves.split_whitespace().enumerate() {
            if plies.next_if_eq(&ply).is_some() {
                frames.push(frame(&board));
            }
            if requested.is_some() && game::drawn(&board, &history) {
                return Err(format!("self-play continued past a draw at ply {ply}"));
            }
            let next = board.play(name)?;
            history.push(board);
            board = next;
        }
        if plies.next().is_some() {
            return Err("sample plies must increase and precede the last move".into());
        }
        let (result, reason) = if board.moves().is_empty() {
            if !board.in_check() {
                ("1/2-1/2", "stalemate")
            } else if board.side > 0 {
                ("0-1", "mate")
            } else {
                ("1-0", "mate")
            }
        } else if game::drawn(&board, &history) {
            ("1/2-1/2", "draw-rule")
        } else {
            ("ongoing", "ongoing")
        };
        if requested.is_some() {
            println!("{result}\t{reason}\t{}", frames.join(" "));
        } else {
            println!("{result}");
        }
    }
    Ok(())
}
