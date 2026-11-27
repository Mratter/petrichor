// A rank occupies the first eight slots of a sixteen-slot row.
// An offset that leaves the board sets a bit in the 0x88 mask.
const PAWN: i8 = 1;
const KNIGHT: i8 = 2;
const BISHOP: i8 = 3;
const ROOK: i8 = 4;
const QUEEN: i8 = 5;
const KING: i8 = 6;
const DIAGONALS: [i8; 4] = [15, 17, -15, -17];
const STRAIGHTS: [i8; 4] = [1, -1, 16, -16];
const NEIGHBORS: [i8; 8] = [1, -1, 16, -16, 15, 17, -15, -17];
const JUMPS: [i8; 8] = [14, 18, 31, 33, -14, -18, -31, -33];
const NONE: u8 = 255;

#[derive(Clone, Copy, Eq, PartialEq, Hash)]
pub struct Board {
    squares: [i8; 128],
    pub side: i8,
    kings: [u8; 2],
    rights: u8,
    ep: u8,
    pub halfmoves: u32,
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub struct Move {
    pub from: u8,
    pub to: u8,
    pub promotion: i8,
}

fn offset(square: u8, delta: i8) -> Option<u8> {
    let dest = square.wrapping_add_signed(delta);
    (dest & 0x88 == 0).then_some(dest)
}

fn square_name(sq: u8) -> [u8; 2] {
    [b'a' + sq % 16, b'1' + sq / 16]
}

impl std::fmt::Display for Move {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        for sq in [self.from, self.to] {
            let [file, rank] = square_name(sq);
            write!(f, "{}{}", file as char, rank as char)?;
        }
        if self.promotion != 0 {
            write!(f, "{}", b"  nbrq"[self.promotion as usize] as char)?;
        }
        Ok(())
    }
}

fn castle_mask(square: u8) -> u8 {
    match square {
        4 => 3,
        0 => 2,
        7 => 1,
        116 => 12,
        112 => 8,
        119 => 4,
        _ => 0,
    }
}

impl Board {
    pub fn from_fen(fen: &str) -> Result<Self, &'static str> {
        let fields: Vec<_> = fen.split_whitespace().collect();
        let [pieces, turn, castling, ep, half, full] = fields[..] else {
            return Err("expected six FEN fields");
        };
        let mut board = Self {
            squares: [0; 128],
            side: match turn {
                "w" => 1,
                "b" => -1,
                _ => return Err("bad side"),
            },
            kings: [NONE; 2],
            rights: 0,
            ep: NONE,
            halfmoves: half.parse().map_err(|_| "bad halfmove clock")?,
        };
        if full.parse::<u32>().ok().filter(|n| *n > 0).is_none() {
            return Err("bad fullmove number");
        }
        let ranks: Vec<_> = pieces.split('/').collect();
        if ranks.len() != 8 {
            return Err("expected eight ranks");
        }
        for (rank, row) in ranks.iter().rev().enumerate() {
            let mut file = 0;
            for c in row.bytes() {
                if (b'1'..=b'8').contains(&c) {
                    file += (c - b'0') as usize;
                } else {
                    let side = if c.is_ascii_uppercase() { 1 } else { -1 };
                    let kind = b" pnbrqk"
                        .iter()
                        .position(|p| *p == c.to_ascii_lowercase())
                        .filter(|k| *k > 0)
                        .ok_or("bad piece")? as i8;
                    if file >= 8 || (kind == PAWN && (rank == 0 || rank == 7)) {
                        return Err("invalid piece placement");
                    }
                    let sq = (rank * 16 + file) as u8;
                    board.squares[sq as usize] = kind * side;
                    if kind == KING {
                        let king = &mut board.kings[(side < 0) as usize];
                        if *king != NONE {
                            return Err("extra king");
                        }
                        *king = sq;
                    }
                    file += 1;
                }
                if file > 8 {
                    return Err("long rank");
                }
            }
            if file != 8 {
                return Err("short rank");
            }
        }
        if board.kings.contains(&NONE) {
            return Err("missing king");
        }
        if castling != "-" {
            for c in castling.bytes() {
                let bit = 1
                    << b"KQkq"
                        .iter()
                        .position(|p| *p == c)
                        .ok_or("bad castling rights")?;
                if board.rights & bit != 0 {
                    return Err("duplicate castling right");
                }
                board.rights |= bit;
            }
        }
        if ep != "-" {
            let bytes = ep.as_bytes();
            let expected = if board.side == 1 { b'6' } else { b'3' };
            if bytes.len() != 2 || !(b'a'..=b'h').contains(&bytes[0]) || bytes[1] != expected {
                return Err("bad en passant square");
            }
            board.ep = (bytes[1] - b'1') * 16 + bytes[0] - b'a';
            if board.at(board.ep) != 0
                || board.at(board.ep.wrapping_add_signed(-16 * board.side)) != -board.side * PAWN
            {
                return Err("missing double pawn push");
            }
        }
        Ok(board)
    }

    pub fn at(&self, sq: u8) -> i8 {
        self.squares[sq as usize]
    }

    fn attacked(&self, sq: u8, by: i8) -> bool {
        for delta in [-16 * by - 1, -16 * by + 1] {
            if offset(sq, delta).is_some_and(|s| self.at(s) == by * PAWN) {
                return true;
            }
        }
        for delta in JUMPS {
            if offset(sq, delta).is_some_and(|s| self.at(s) == by * KNIGHT) {
                return true;
            }
        }
        for (i, delta) in NEIGHBORS.into_iter().enumerate() {
            let slider = if i < 4 { ROOK } else { BISHOP };
            let mut cur = sq;
            while let Some(next) = offset(cur, delta) {
                let piece = self.at(next) * by;
                if piece != 0 {
                    if piece == QUEEN || piece == slider || (piece == KING && cur == sq) {
                        return true;
                    }
                    break;
                }
                cur = next;
            }
        }
        false
    }

    pub fn same_position(&self, other: &Board) -> bool {
        if self.side != other.side || self.rights != other.rights || self.squares != other.squares {
            return false;
        }
        let effective_ep = |b: &Board| {
            if b.ep != NONE
                && b.moves()
                    .iter()
                    .any(|(m, _)| m.to == b.ep && b.at(m.from).abs() == PAWN)
            {
                b.ep
            } else {
                NONE
            }
        };
        self.ep == other.ep || effective_ep(self) == effective_ep(other)
    }

    pub fn in_check(&self) -> bool {
        self.attacked(self.kings[(self.side < 0) as usize], -self.side)
    }

    fn apply(&self, m: Move) -> Self {
        let mut child = *self;
        let piece = self.at(m.from);
        let kind = piece.abs();
        child.halfmoves = if kind == PAWN || self.at(m.to) != 0 {
            0
        } else {
            self.halfmoves.saturating_add(1)
        };
        child.squares[m.from as usize] = 0;
        child.squares[m.to as usize] = if m.promotion != 0 {
            m.promotion * self.side
        } else {
            piece
        };
        child.ep = NONE;
        if kind == PAWN {
            if m.to == self.ep {
                child.squares[m.to.wrapping_add_signed(-16 * self.side) as usize] = 0;
            }
            if m.from.abs_diff(m.to) == 32 {
                child.ep = m.from.wrapping_add_signed(16 * self.side);
            }
        }
        if kind == KING {
            child.kings[(self.side < 0) as usize] = m.to;
            if m.from.abs_diff(m.to) == 2 {
                let (rook, dest) = if m.to > m.from {
                    (m.from + 3, m.from + 1)
                } else {
                    (m.from - 4, m.from - 1)
                };
                child.squares[rook as usize] = 0;
                child.squares[dest as usize] = ROOK * self.side;
            }
        }
        child.rights &= !(castle_mask(m.from) | castle_mask(m.to));
        child.side = -self.side;
        child
    }

    pub fn legal_moves(&self, mut visit: impl FnMut(Move, Board)) {
        self.generate(false, |m, b| {
            visit(m, b);
            false
        });
    }

    /// Stop when the visitor accepts a legal child. Tactical mode includes
    /// promotions and en passant, and skips constructing quiet children.
    pub fn generate(&self, tactical: bool, mut accept: impl FnMut(Move, Board) -> bool) -> bool {
        let side = self.side;
        let mut emit = |from, to, promotion| {
            let m = Move {
                from,
                to,
                promotion,
            };
            if tactical && !self.tactical(m) {
                return false;
            }
            let child = self.apply(m);
            !child.attacked(child.kings[(side < 0) as usize], -side) && accept(m, child)
        };
        for rank in 0..8 {
            for file in 0..8 {
                let from = rank * 16 + file;
                let kind = self.at(from) * side;
                if kind <= 0 {
                    continue;
                }
                if kind == PAWN {
                    let step = 16 * side;
                    for delta in [step, step - 1, step + 1] {
                        let Some(to) = offset(from, delta) else {
                            continue;
                        };
                        let target = self.at(to) * side;
                        if delta == step {
                            if target != 0 {
                                continue;
                            }
                            if rank == if side == 1 { 1 } else { 6 } {
                                let two = to.wrapping_add_signed(step);
                                if self.at(two) == 0 {
                                    if emit(from, two, 0) {
                                        return true;
                                    }
                                }
                            }
                        } else if (target >= 0 && to != self.ep) || target == -KING {
                            continue;
                        }
                        if to / 16 == 0 || to / 16 == 7 {
                            for promo in [QUEEN, ROOK, BISHOP, KNIGHT] {
                                if emit(from, to, promo) {
                                    return true;
                                }
                            }
                        } else {
                            if emit(from, to, 0) {
                                return true;
                            }
                        }
                    }
                    continue;
                }
                let directions = match kind {
                    KNIGHT => &JUMPS[..],
                    BISHOP => &DIAGONALS[..],
                    ROOK => &STRAIGHTS[..],
                    _ => &NEIGHBORS[..],
                };
                for &delta in directions {
                    let mut cur = from;
                    while let Some(to) = offset(cur, delta) {
                        let target = self.at(to) * side;
                        if target > 0 || target == -KING {
                            break;
                        }
                        if emit(from, to, 0) {
                            return true;
                        }
                        if target != 0 || kind == KING || kind == KNIGHT {
                            break;
                        }
                        cur = to;
                    }
                }
                let home = if side == 1 { 4 } else { 116 };
                if kind != KING || from != home {
                    continue;
                }
                let rights = self.rights >> if side == 1 { 0 } else { 2 };
                for (bit, dir, rook) in [(1, 1i8, home + 3), (2, -1, home - 4)] {
                    if rights & bit == 0 || self.at(rook) != ROOK * side {
                        continue;
                    }
                    let through = home.wrapping_add_signed(dir);
                    let to = through.wrapping_add_signed(dir);
                    if self.at(through) != 0
                        || self.at(to) != 0
                        || (dir < 0 && self.at(home - 3) != 0)
                    {
                        continue;
                    }
                    if !self.in_check() && !self.attacked(through, -side) {
                        if emit(from, to, 0) {
                            return true;
                        }
                    }
                }
            }
        }
        false
    }

    pub fn tactical(&self, m: Move) -> bool {
        m.promotion != 0
            || self.at(m.to) != 0
            || self.at(m.from).abs() == PAWN && m.from % 16 != m.to % 16
    }

    pub fn perft(&self, depth: u8) -> u128 {
        if depth == 0 {
            return 1;
        }
        let mut nodes = 0;
        self.legal_moves(|_, child| {
            nodes += if depth == 1 {
                1
            } else {
                child.perft(depth - 1)
            }
        });
        nodes
    }

    pub fn cached_perft(
        &self,
        depth: u8,
        cache: &mut std::collections::HashMap<(Board, u8), u128>,
    ) -> u128 {
        if depth < 2 {
            return self.perft(depth);
        }
        // Perft ignores draw claims. Positions with different clocks have identical subtrees.
        let key = (
            Self {
                halfmoves: 0,
                ..*self
            },
            depth,
        );
        if let Some(n) = cache.get(&key) {
            return *n;
        }
        let mut nodes = 0;
        self.legal_moves(|_, child| nodes += child.cached_perft(depth - 1, cache));
        if cache.len() >= 200_000 {
            cache.clear()
        }
        cache.insert(key, nodes);
        nodes
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn moves(fen: &str) -> Vec<String> {
        let b = Board::from_fen(fen).unwrap();
        let mut moves = Vec::new();
        b.legal_moves(|m, _| moves.push(m.to_string()));
        moves
    }

    #[test]
    fn exposed_king_forbids_en_passant() {
        assert!(!moves("7k/8/8/r4pPK/8/8/8/8 w - f6 0 1").contains(&"g5f6".into()));
        assert!(moves("7k/8/8/5pPK/8/8/8/8 w - f6 0 1").contains(&"g5f6".into()));
    }
    #[test]
    fn crossing_check_forbids_castling() {
        assert!(!moves("k4r2/8/8/8/8/8/8/4K2R w K - 0 1").contains(&"e1g1".into()));
    }
    #[test]
    fn promotions_include_all_four_pieces() {
        let mut list = moves("7k/P7/8/8/8/8/8/7K w - - 0 1");
        list.retain(|s| s.starts_with("a7a8"));
        list.sort();
        assert_eq!(list, ["a7a8b", "a7a8n", "a7a8q", "a7a8r"]);
    }
    #[test]
    fn rejects_malformed_fen() {
        for fen in [
            "",
            "8/8/8/8/8/8/8/8 w - - 0 1",
            "7k/8/8/8/8/8/8/7K w - z6 0 1",
        ] {
            assert!(Board::from_fen(fen).is_err());
        }
    }

    #[test]
    fn cached_count_matches_direct_count() {
        let b = Board::from_fen("8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1").unwrap();
        assert_eq!(b.cached_perft(4, &mut Default::default()), b.perft(4));
    }

    #[test]
    fn rook_capture_retires_both_castling_rights_on_that_file() {
        let b = Board::from_fen("r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1").unwrap();
        let child = b.apply(Move {
            from: 0,
            to: 112,
            promotion: 0,
        });
        assert_eq!(child.rights, 5);
        assert_eq!(child.halfmoves, 0);
    }
}
