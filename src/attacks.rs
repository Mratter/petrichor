// Attack tables for the bitboard engine. Square 0 is a1, 7 is h1, 63 is h8.
// Sliding attacks use "magic" multiplication: the blockers on a piece's rays
// are multiplied by a constant so that their bits land in the top of the
// word, which then indexes a precomputed table. The constants are found at
// startup by a seeded random search, so nothing here is copied from elsewhere.
use std::sync::LazyLock;

pub const RANK_1: u64 = 0xff;

struct Magic {
    mask: u64,
    magic: u64,
    shift: u32,
    offset: usize,
}

pub struct Tables {
    pub knight: [u64; 64],
    pub king: [u64; 64],
    pub pawn: [[u64; 64]; 2],
    rook: Vec<Magic>,
    bishop: Vec<Magic>,
    slides: Vec<u64>,
}

const ROOK_DIRS: [(i32, i32); 4] = [(1, 0), (-1, 0), (0, 1), (0, -1)];
const BISHOP_DIRS: [(i32, i32); 4] = [(1, 1), (1, -1), (-1, 1), (-1, -1)];

fn ray_attacks(sq: usize, blockers: u64, dirs: &[(i32, i32); 4]) -> u64 {
    let mut out = 0;
    for &(df, dr) in dirs {
        let (mut f, mut r) = ((sq % 8) as i32, (sq / 8) as i32);
        loop {
            f += df;
            r += dr;
            if !(0..8).contains(&f) || !(0..8).contains(&r) {
                break;
            }
            let bit = 1u64 << (r * 8 + f);
            out |= bit;
            if blockers & bit != 0 {
                break;
            }
        }
    }
    out
}

// The relevant blockers exclude the last square of each ray: a piece there
// cannot hide anything behind it.
fn relevant_mask(sq: usize, dirs: &[(i32, i32); 4]) -> u64 {
    let mut out = 0;
    for &(df, dr) in dirs {
        let (mut f, mut r) = ((sq % 8) as i32, (sq / 8) as i32);
        loop {
            f += df;
            r += dr;
            let (nf, nr) = (f + df, r + dr);
            if !(0..8).contains(&nf) || !(0..8).contains(&nr) {
                break;
            }
            out |= 1u64 << (r * 8 + f);
        }
    }
    out
}

struct Rng(u64);
impl Rng {
    fn next(&mut self) -> u64 {
        // xorshift64*
        self.0 ^= self.0 >> 12;
        self.0 ^= self.0 << 25;
        self.0 ^= self.0 >> 27;
        self.0.wrapping_mul(0x2545_f491_4f6c_dd1d)
    }
    fn sparse(&mut self) -> u64 {
        self.next() & self.next() & self.next()
    }
}

fn find_magics(dirs: &[(i32, i32); 4], slides: &mut Vec<u64>, rng: &mut Rng) -> Vec<Magic> {
    let mut out = Vec::with_capacity(64);
    for sq in 0..64 {
        let mask = relevant_mask(sq, dirs);
        let bits = mask.count_ones();
        let mut subsets = Vec::new();
        let mut sub = 0u64;
        loop {
            subsets.push((sub, ray_attacks(sq, sub, dirs)));
            sub = sub.wrapping_sub(mask) & mask;
            if sub == 0 {
                break;
            }
        }
        let size = 1usize << bits;
        let mut table = vec![0u64; size];
        let mut used = vec![0u32; size];
        let mut attempt = 0u32;
        let magic = loop {
            let candidate = rng.sparse();
            if (mask.wrapping_mul(candidate) >> 56).count_ones() < 6 {
                continue;
            }
            attempt += 1;
            let ok = subsets.iter().all(|&(blockers, attacks)| {
                let i = (blockers.wrapping_mul(candidate) >> (64 - bits)) as usize;
                if used[i] != attempt {
                    used[i] = attempt;
                    table[i] = attacks;
                    true
                } else {
                    table[i] == attacks
                }
            });
            if ok {
                break candidate;
            }
        };
        let offset = slides.len();
        slides.extend_from_slice(&table);
        out.push(Magic {
            mask,
            magic,
            shift: 64 - bits,
            offset,
        });
    }
    out
}

fn leaper(sq: usize, steps: &[(i32, i32)]) -> u64 {
    let (f, r) = ((sq % 8) as i32, (sq / 8) as i32);
    steps
        .iter()
        .filter(|(df, dr)| (0..8).contains(&(f + df)) && (0..8).contains(&(r + dr)))
        .fold(0, |acc, (df, dr)| acc | 1u64 << ((r + dr) * 8 + f + df))
}

pub static TABLES: LazyLock<Tables> = LazyLock::new(|| {
    let knight_steps = [(1, 2), (2, 1), (2, -1), (1, -2), (-1, -2), (-2, -1), (-2, 1), (-1, 2)];
    let king_steps = [(1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1)];
    let mut rng = Rng(0x9e37_79b9_7f4a_7c15);
    let mut slides = Vec::new();
    let rook = find_magics(&ROOK_DIRS, &mut slides, &mut rng);
    let bishop = find_magics(&BISHOP_DIRS, &mut slides, &mut rng);
    Tables {
        knight: std::array::from_fn(|sq| leaper(sq, &knight_steps)),
        king: std::array::from_fn(|sq| leaper(sq, &king_steps)),
        // pawn[color][sq]: squares a pawn of that color on sq attacks.
        pawn: [
            std::array::from_fn(|sq| leaper(sq, &[(-1, 1), (1, 1)])),
            std::array::from_fn(|sq| leaper(sq, &[(-1, -1), (1, -1)])),
        ],
        rook,
        bishop,
        slides,
    }
});

#[inline]
fn slide(m: &Magic, slides: &[u64], occ: u64) -> u64 {
    slides[m.offset + ((occ & m.mask).wrapping_mul(m.magic) >> m.shift) as usize]
}

#[inline]
pub fn rook(sq: usize, occ: u64) -> u64 {
    let t = &*TABLES;
    slide(&t.rook[sq], &t.slides, occ)
}

#[inline]
pub fn bishop(sq: usize, occ: u64) -> u64 {
    let t = &*TABLES;
    slide(&t.bishop[sq], &t.slides, occ)
}

#[inline]
pub fn knight(sq: usize) -> u64 {
    TABLES.knight[sq]
}

#[inline]
pub fn king(sq: usize) -> u64 {
    TABLES.king[sq]
}

#[inline]
pub fn pawn(color: usize, sq: usize) -> u64 {
    TABLES.pawn[color][sq]
}

/// Iterate over the set squares of a bitboard, lowest first.
pub struct Squares(pub u64);
impl Iterator for Squares {
    type Item = usize;
    #[inline]
    fn next(&mut self) -> Option<usize> {
        if self.0 == 0 {
            return None;
        }
        let sq = self.0.trailing_zeros() as usize;
        self.0 &= self.0 - 1;
        Some(sq)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn magic_lookups_match_ray_walks() {
        let mut rng = Rng(12345);
        for _ in 0..2000 {
            let occ = rng.next() & rng.next();
            for sq in 0..64 {
                assert_eq!(rook(sq, occ), ray_attacks(sq, occ, &ROOK_DIRS));
                assert_eq!(bishop(sq, occ), ray_attacks(sq, occ, &BISHOP_DIRS));
            }
        }
    }
}
