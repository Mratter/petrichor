// Bitboard position: one 64-bit set per piece kind and per color, plus a
// square-indexed mailbox for "what stands here". Moves are applied by copying
// the position (about 150 bytes) and editing the copy, so undoing a move is
// just dropping the copy.
use crate::attacks::{self, RANK_1, Squares};
use std::sync::LazyLock;

pub const WHITE: usize = 0;
pub const BLACK: usize = 1;
pub const PAWN: usize = 0;
pub const KNIGHT: usize = 1;
pub const BISHOP: usize = 2;
pub const ROOK: usize = 3;
pub const QUEEN: usize = 4;
pub const KING: usize = 5;
pub const NO_PIECE: u8 = 12;
pub const NO_SQUARE: u8 = 64;
pub const START: &str = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1";

/// Exchange values used by SEE and move ordering, in centipawns.
pub const SEE_VALUE: [i32; 6] = [100, 300, 300, 500, 900, 0];

pub fn piece(color: usize, kind: usize) -> u8 {
    (color * 6 + kind) as u8
}

// A move packs from (6 bits), to (6 bits) and a 4-bit flag.
#[derive(Clone, Copy, PartialEq, Eq, Debug, Default, Hash)]
pub struct Move(pub u16);
pub const QUIET: u16 = 0;
pub const DOUBLE_PUSH: u16 = 1;
pub const CASTLE: u16 = 2;
pub const EN_PASSANT: u16 = 3;
// Flags 4..=7 promote to knight, bishop, rook, queen.

impl Move {
    pub const NONE: Move = Move(0);
    pub fn new(from: usize, to: usize, flag: u16) -> Self {
        Move(from as u16 | (to as u16) << 6 | flag << 12)
    }
    pub fn from(self) -> usize {
        (self.0 & 63) as usize
    }
    pub fn to(self) -> usize {
        (self.0 >> 6 & 63) as usize
    }
    pub fn flag(self) -> u16 {
        self.0 >> 12
    }
    pub fn promotion(self) -> Option<usize> {
        (self.flag() >= 4).then(|| (self.flag() - 3) as usize)
    }
}

impl std::fmt::Display for Move {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        if *self == Move::NONE {
            return write!(f, "0000");
        }
        let name = |sq: usize| format!("{}{}", (b'a' + (sq % 8) as u8) as char, sq / 8 + 1);
        write!(f, "{}{}", name(self.from()), name(self.to()))?;
        if let Some(kind) = self.promotion() {
            write!(f, "{}", b"pnbrqk"[kind] as char)?;
        }
        Ok(())
    }
}

pub struct MoveList {
    pub moves: [Move; 256],
    pub len: usize,
}
impl MoveList {
    pub fn new() -> Self {
        Self {
            moves: [Move::NONE; 256],
            len: 0,
        }
    }
    fn push(&mut self, m: Move) {
        self.moves[self.len] = m;
        self.len += 1;
    }
    pub fn as_slice(&self) -> &[Move] {
        &self.moves[..self.len]
    }
}

struct Keys {
    piece: [[u64; 64]; 12],
    side: u64,
    castle: [u64; 16],
    ep_file: [u64; 8],
}
static KEYS: LazyLock<Keys> = LazyLock::new(|| {
    let mut state = 0x1234_5678_9abc_def1u64;
    let mut next = || {
        // SplitMix64
        state = state.wrapping_add(0x9e37_79b9_7f4a_7c15);
        let mut z = state;
        z = (z ^ (z >> 30)).wrapping_mul(0xbf58_476d_1ce4_e5b9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94d0_49bb_1331_11eb);
        z ^ (z >> 31)
    };
    Keys {
        piece: std::array::from_fn(|_| std::array::from_fn(|_| next())),
        side: next(),
        castle: std::array::from_fn(|_| next()),
        ep_file: std::array::from_fn(|_| next()),
    }
});

// Castling rights: 1 white king side, 2 white queen side, 4 and 8 for black.
// Any move from or to one of these squares retires the listed rights.
const fn castle_keep(sq: usize) -> u8 {
    match sq {
        0 => !2,
        4 => !3,
        7 => !1,
        56 => !8,
        60 => !12,
        63 => !4,
        _ => !0,
    }
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub struct Position {
    pub pieces: [u64; 6],
    pub colors: [u64; 2],
    pub board: [u8; 64],
    pub side: usize,
    pub castling: u8,
    pub ep: u8,
    pub halfmove: u16,
    pub fullmove: u16,
    pub hash: u64,
}

impl Position {
    pub fn startpos() -> Self {
        Self::from_fen(START).unwrap()
    }

    fn empty() -> Self {
        Self {
            pieces: [0; 6],
            colors: [0; 2],
            board: [NO_PIECE; 64],
            side: WHITE,
            castling: 0,
            ep: NO_SQUARE,
            halfmove: 0,
            fullmove: 1,
            hash: 0,
        }
    }

    pub fn from_fen(fen: &str) -> Result<Self, String> {
        let fields: Vec<_> = fen.split_whitespace().collect();
        if fields.len() < 4 || fields.len() > 6 {
            return Err("expected four to six FEN fields".into());
        }
        let mut p = Self::empty();
        let ranks: Vec<_> = fields[0].split('/').collect();
        if ranks.len() != 8 {
            return Err("expected eight ranks".into());
        }
        for (i, row) in ranks.iter().enumerate() {
            let rank = 7 - i;
            let mut file = 0;
            for c in row.chars() {
                if let Some(d) = c.to_digit(10) {
                    file += d as usize;
                } else {
                    let kind = "pnbrqk"
                        .find(c.to_ascii_lowercase())
                        .ok_or("bad piece letter")?;
                    let color = if c.is_ascii_uppercase() { WHITE } else { BLACK };
                    if file >= 8 || (kind == PAWN && (rank == 0 || rank == 7)) {
                        return Err("invalid piece placement".into());
                    }
                    p.put(rank * 8 + file, piece(color, kind));
                    file += 1;
                }
            }
            if file != 8 {
                return Err("rank does not have eight files".into());
            }
        }
        for color in [WHITE, BLACK] {
            if p.bb(color, KING).count_ones() != 1 {
                return Err("each side needs exactly one king".into());
            }
        }
        p.side = match fields[1] {
            "w" => WHITE,
            "b" => BLACK,
            _ => return Err("bad side to move".into()),
        };
        if fields[2] != "-" {
            for c in fields[2].chars() {
                let bit = 1 << "KQkq".find(c).ok_or("bad castling rights")?;
                p.castling |= bit;
            }
        }
        // Drop rights whose king or rook is not at home.
        for (bit, king, rook, color) in [(1, 4, 7, WHITE), (2, 4, 0, WHITE), (4, 60, 63, BLACK), (8, 60, 56, BLACK)] {
            if p.board[king] != piece(color, KING) || p.board[rook] != piece(color, ROOK) {
                p.castling &= !bit;
            }
        }
        if fields[3] != "-" {
            let b = fields[3].as_bytes();
            let rank = if p.side == WHITE { b'6' } else { b'3' };
            if b.len() != 2 || !(b'a'..=b'h').contains(&b[0]) || b[1] != rank {
                return Err("bad en passant square".into());
            }
            p.ep = ((b[1] - b'1') * 8 + b[0] - b'a') as u8;
        }
        p.halfmove = fields.get(4).map_or(Ok(0), |s| s.parse()).map_err(|_| "bad halfmove clock")?;
        p.fullmove = fields.get(5).map_or(Ok(1), |s| s.parse()).map_err(|_| "bad fullmove number")?;
        p.hash ^= KEYS.castle[p.castling as usize];
        if p.side == BLACK {
            p.hash ^= KEYS.side;
        }
        if p.ep != NO_SQUARE {
            if p.ep_capturable() {
                p.hash ^= KEYS.ep_file[p.ep as usize % 8];
            } else {
                p.ep = NO_SQUARE;
            }
        }
        if p.is_attacked(p.king_square(p.side ^ 1), p.side) {
            return Err("side not to move is in check".into());
        }
        Ok(p)
    }

    pub fn to_fen(&self) -> String {
        let mut s = String::new();
        for rank in (0..8).rev() {
            let mut gap = 0;
            for file in 0..8 {
                let pc = self.board[rank * 8 + file];
                if pc == NO_PIECE {
                    gap += 1;
                    continue;
                }
                if gap > 0 {
                    s.push_str(&gap.to_string());
                    gap = 0;
                }
                s.push(b"PNBRQKpnbrqk"[pc as usize] as char);
            }
            if gap > 0 {
                s.push_str(&gap.to_string());
            }
            if rank > 0 {
                s.push('/');
            }
        }
        s.push_str(if self.side == WHITE { " w " } else { " b " });
        let rights: String = "KQkq"
            .chars()
            .enumerate()
            .filter(|(i, _)| self.castling & 1 << i != 0)
            .map(|(_, c)| c)
            .collect();
        s.push_str(if rights.is_empty() { "-" } else { &rights });
        if self.ep == NO_SQUARE {
            s.push_str(" -");
        } else {
            s.push_str(&format!(" {}{}", (b'a' + self.ep % 8) as char, self.ep / 8 + 1));
        }
        format!("{s} {} {}", self.halfmove, self.fullmove)
    }

    #[inline]
    pub fn bb(&self, color: usize, kind: usize) -> u64 {
        self.pieces[kind] & self.colors[color]
    }
    #[inline]
    pub fn occupied(&self) -> u64 {
        self.colors[0] | self.colors[1]
    }
    #[inline]
    pub fn king_square(&self, color: usize) -> usize {
        self.bb(color, KING).trailing_zeros() as usize
    }

    fn put(&mut self, sq: usize, pc: u8) {
        let bit = 1u64 << sq;
        self.pieces[pc as usize % 6] |= bit;
        self.colors[pc as usize / 6] |= bit;
        self.board[sq] = pc;
        self.hash ^= KEYS.piece[pc as usize][sq];
    }
    fn remove(&mut self, sq: usize) {
        let pc = self.board[sq];
        let bit = 1u64 << sq;
        self.pieces[pc as usize % 6] &= !bit;
        self.colors[pc as usize / 6] &= !bit;
        self.board[sq] = NO_PIECE;
        self.hash ^= KEYS.piece[pc as usize][sq];
    }

    fn ep_capturable(&self) -> bool {
        attacks::pawn(self.side ^ 1, self.ep as usize) & self.bb(self.side, PAWN) != 0
    }

    /// All pieces of both colors that attack `sq`, given an occupancy.
    pub fn attackers(&self, sq: usize, occ: u64) -> u64 {
        let diag = self.pieces[BISHOP] | self.pieces[QUEEN];
        let line = self.pieces[ROOK] | self.pieces[QUEEN];
        (attacks::pawn(WHITE, sq) & self.bb(BLACK, PAWN))
            | (attacks::pawn(BLACK, sq) & self.bb(WHITE, PAWN))
            | (attacks::knight(sq) & self.pieces[KNIGHT])
            | (attacks::king(sq) & self.pieces[KING])
            | (attacks::bishop(sq, occ) & diag)
            | (attacks::rook(sq, occ) & line)
    }

    pub fn is_attacked(&self, sq: usize, by: usize) -> bool {
        let them = self.colors[by];
        let occ = self.occupied();
        attacks::pawn(by ^ 1, sq) & self.pieces[PAWN] & them != 0
            || attacks::knight(sq) & self.pieces[KNIGHT] & them != 0
            || attacks::king(sq) & self.pieces[KING] & them != 0
            || attacks::bishop(sq, occ) & (self.pieces[BISHOP] | self.pieces[QUEEN]) & them != 0
            || attacks::rook(sq, occ) & (self.pieces[ROOK] | self.pieces[QUEEN]) & them != 0
    }

    pub fn in_check(&self) -> bool {
        self.is_attacked(self.king_square(self.side), self.side ^ 1)
    }

    pub fn is_capture(&self, m: Move) -> bool {
        self.board[m.to()] != NO_PIECE || m.flag() == EN_PASSANT
    }
    /// Captures and promotions: the moves quiescence search looks at.
    pub fn is_noisy(&self, m: Move) -> bool {
        self.is_capture(m) || m.promotion().is_some()
    }
    pub fn captured_kind(&self, m: Move) -> usize {
        if m.flag() == EN_PASSANT {
            PAWN
        } else {
            self.board[m.to()] as usize % 6
        }
    }
    pub fn moved_kind(&self, m: Move) -> usize {
        self.board[m.from()] as usize % 6
    }

    /// Apply a pseudo-legal move to a copy. The caller checks legality.
    pub fn make(&self, m: Move) -> Self {
        let mut p = *self;
        let us = self.side;
        let (from, to) = (m.from(), m.to());
        let moving = self.board[from];
        let kind = moving as usize % 6;
        p.halfmove += 1;
        if p.ep != NO_SQUARE {
            p.hash ^= KEYS.ep_file[p.ep as usize % 8];
            p.ep = NO_SQUARE;
        }
        if self.board[to] != NO_PIECE {
            p.remove(to);
            p.halfmove = 0;
        }
        p.remove(from);
        p.put(to, m.promotion().map_or(moving, |k| piece(us, k)));
        match m.flag() {
            EN_PASSANT => p.remove(to ^ 8),
            CASTLE => {
                let (rook_from, rook_to) = match to {
                    6 => (7, 5),
                    2 => (0, 3),
                    62 => (63, 61),
                    _ => (56, 59),
                };
                p.remove(rook_from);
                p.put(rook_to, piece(us, ROOK));
            }
            _ => {}
        }
        if kind == PAWN {
            p.halfmove = 0;
            if m.flag() == DOUBLE_PUSH {
                p.ep = ((from + to) / 2) as u8;
                p.side = us ^ 1;
                // Only record the square when a pawn could actually take there,
                // so that repetitions compare like with like.
                if p.ep_capturable() {
                    p.hash ^= KEYS.ep_file[p.ep as usize % 8];
                } else {
                    p.ep = NO_SQUARE;
                }
            }
        }
        let rights = p.castling & castle_keep(from) & castle_keep(to);
        p.hash ^= KEYS.castle[p.castling as usize] ^ KEYS.castle[rights as usize];
        p.castling = rights;
        p.side = us ^ 1;
        p.hash ^= KEYS.side;
        p.fullmove += us as u16;
        p
    }

    /// True when the side that just moved did not leave its king attacked.
    pub fn legal_after(&self) -> bool {
        !self.is_attacked(self.king_square(self.side ^ 1), self.side)
    }

    pub fn make_null(&self) -> Self {
        let mut p = *self;
        if p.ep != NO_SQUARE {
            p.hash ^= KEYS.ep_file[p.ep as usize % 8];
            p.ep = NO_SQUARE;
        }
        p.side ^= 1;
        p.hash ^= KEYS.side;
        p.halfmove += 1;
        p
    }

    /// Pseudo-legal moves. With `noisy`, only captures and queen promotions.
    pub fn generate(&self, list: &mut MoveList, noisy: bool) {
        let us = self.side;
        let them = us ^ 1;
        let occ = self.occupied();
        let enemies = self.colors[them];
        let targets = if noisy { enemies } else { !self.colors[us] };
        let forward: i32 = if us == WHITE { 8 } else { -8 };
        let start_rank = if us == WHITE { RANK_1 << 8 } else { RANK_1 << 48 };
        let last_rank = RANK_1 | RANK_1 << 56;
        for from in Squares(self.bb(us, PAWN)) {
            let one = (from as i32 + forward) as usize;
            let add = |to: usize, flag: u16, list: &mut MoveList| {
                if 1u64 << to & last_rank != 0 {
                    list.push(Move::new(from, to, 7));
                    if !noisy {
                        for promo in 4..7 {
                            list.push(Move::new(from, to, promo));
                        }
                    }
                } else if !noisy || flag == EN_PASSANT || self.board[to] != NO_PIECE {
                    list.push(Move::new(from, to, flag));
                }
            };
            if occ & 1u64 << one == 0 {
                if !noisy || 1u64 << one & last_rank != 0 {
                    add(one, QUIET, list);
                }
                let two = (one as i32 + forward) as usize;
                if !noisy && 1u64 << from & start_rank != 0 && occ & 1u64 << two == 0 {
                    list.push(Move::new(from, two, DOUBLE_PUSH));
                }
            }
            for to in Squares(attacks::pawn(us, from) & enemies) {
                add(to, QUIET, list);
            }
            if self.ep != NO_SQUARE && attacks::pawn(us, from) & 1u64 << self.ep != 0 {
                add(self.ep as usize, EN_PASSANT, list);
            }
        }
        for kind in KNIGHT..=KING {
            for from in Squares(self.bb(us, kind)) {
                let reach = match kind {
                    KNIGHT => attacks::knight(from),
                    BISHOP => attacks::bishop(from, occ),
                    ROOK => attacks::rook(from, occ),
                    QUEEN => attacks::bishop(from, occ) | attacks::rook(from, occ),
                    _ => attacks::king(from),
                };
                for to in Squares(reach & targets) {
                    list.push(Move::new(from, to, QUIET));
                }
            }
        }
        if noisy || self.castling == 0 {
            return;
        }
        // The king may not castle out of or through check; landing in check
        // is caught by the ordinary legality test after the move.
        let (shift, king_bit, queen_bit) = if us == WHITE { (0, 1, 2) } else { (56, 4, 8) };
        let home = 4 + shift;
        if self.castling & king_bit != 0
            && occ & (0x60 << shift) == 0
            && !self.is_attacked(home, them)
            && !self.is_attacked(home + 1, them)
        {
            list.push(Move::new(home, home + 2, CASTLE));
        }
        if self.castling & queen_bit != 0
            && occ & (0x0e << shift) == 0
            && !self.is_attacked(home, them)
            && !self.is_attacked(home - 1, them)
        {
            list.push(Move::new(home, home - 2, CASTLE));
        }
    }

    pub fn legal_moves(&self) -> Vec<(Move, Position)> {
        let mut list = MoveList::new();
        self.generate(&mut list, false);
        list.as_slice()
            .iter()
            .map(|&m| (m, self.make(m)))
            .filter(|(_, p)| p.legal_after())
            .collect()
    }

    pub fn parse_move(&self, text: &str) -> Option<Move> {
        self.legal_moves()
            .into_iter()
            .map(|(m, _)| m)
            .find(|m| m.to_string() == text)
    }

    pub fn has_legal_move(&self) -> bool {
        let mut list = MoveList::new();
        self.generate(&mut list, false);
        list.as_slice().iter().any(|&m| self.make(m).legal_after())
    }

    /// Neither side can ever mate: bare kings, or one minor piece in total.
    pub fn insufficient_material(&self) -> bool {
        self.pieces[PAWN] | self.pieces[ROOK] | self.pieces[QUEEN] == 0
            && (self.pieces[KNIGHT] | self.pieces[BISHOP]).count_ones() <= 1
    }

    /// Static exchange evaluation: does the capture sequence on the target
    /// square gain at least `threshold` when both sides always recapture with
    /// their least valuable attacker and may stop at any point?
    pub fn see_ge(&self, m: Move, threshold: i32) -> bool {
        if m.flag() == CASTLE {
            return threshold <= 0;
        }
        let (from, to) = (m.from(), m.to());
        let mut swap = SEE_VALUE[self.captured_kind(m)] * i32::from(self.is_capture(m)) - threshold;
        if swap < 0 {
            return false;
        }
        swap = SEE_VALUE[self.moved_kind(m)] - swap;
        if swap <= 0 {
            return true;
        }
        let mut occ = self.occupied() ^ (1u64 << from) ^ (1u64 << to);
        if m.flag() == EN_PASSANT {
            occ ^= 1u64 << (to ^ 8);
        }
        let diag = self.pieces[BISHOP] | self.pieces[QUEEN];
        let line = self.pieces[ROOK] | self.pieces[QUEEN];
        let mut attackers = self.attackers(to, occ) & occ;
        let mut stm = self.side;
        let mut result = true;
        loop {
            stm ^= 1;
            attackers &= occ;
            let mine = attackers & self.colors[stm];
            if mine == 0 {
                break;
            }
            result = !result;
            let Some(kind) = (PAWN..=KING).find(|&k| mine & self.pieces[k] != 0) else {
                break;
            };
            if kind == KING {
                // The king may only capture last.
                if attackers & self.colors[stm ^ 1] != 0 {
                    result = !result;
                }
                break;
            }
            swap = SEE_VALUE[kind] - swap;
            if swap < i32::from(result) {
                break;
            }
            let bit = mine & self.pieces[kind];
            occ ^= bit & bit.wrapping_neg();
            if matches!(kind, PAWN | BISHOP | QUEEN) {
                attackers |= attacks::bishop(to, occ) & diag;
            }
            if matches!(kind, ROOK | QUEEN) {
                attackers |= attacks::rook(to, occ) & line;
            }
        }
        result
    }

    pub fn perft(&self, depth: u32) -> u64 {
        let mut list = MoveList::new();
        self.generate(&mut list, false);
        let mut nodes = 0;
        for &m in list.as_slice() {
            let child = self.make(m);
            if child.legal_after() {
                nodes += if depth <= 1 { 1 } else { child.perft(depth - 1) };
            }
        }
        if depth == 0 { 1 } else { nodes }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn count(fen: &str, depth: u32) -> u64 {
        Position::from_fen(fen).unwrap().perft(depth)
    }
    #[test]
    fn standard_perft_counts() {
        assert_eq!(count(START, 4), 197_281);
        let kiwipete = "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1";
        assert_eq!(count(kiwipete, 3), 97_862);
        assert_eq!(count("8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1", 5), 674_624);
    }
    #[test]
    fn incremental_hash_matches_fresh_hash() {
        let p = Position::from_fen("r3k2r/1P6/8/3pP3/8/8/6p1/R3K2R w KQkq d6 0 1").unwrap();
        for (_, child) in p.legal_moves() {
            assert_eq!(child.hash, Position::from_fen(&child.to_fen()).unwrap().hash);
            for (_, grandchild) in child.legal_moves() {
                let fresh = Position::from_fen(&grandchild.to_fen()).unwrap();
                assert_eq!(grandchild.hash, fresh.hash, "{}", grandchild.to_fen());
            }
        }
    }
    #[test]
    fn exchange_evaluation() {
        // A rook takes a pawn defended by a pawn: loses material.
        let p = Position::from_fen("4k3/8/3p4/4p3/8/8/4R3/4K3 w - - 0 1").unwrap();
        let m = p.parse_move("e2e5").unwrap();
        assert!(!p.see_ge(m, 0));
        // An undefended pawn wins material.
        let p = Position::from_fen("4k3/8/8/4p3/8/8/4R3/4K3 w - - 0 1").unwrap();
        let m = p.parse_move("e2e5").unwrap();
        assert!(p.see_ge(m, 100) && !p.see_ge(m, 101));
    }
}
