//! Small text repairs shared by the scanner, the artist keys and the typo-tolerant search.

/// A lowercase Latin letter without its accent ("é" -> "e", "ł" -> "l"); any other character is returned unchanged.
/// Callers lowercase first.
pub fn fold(c: char) -> char {
    match c {
        'à' | 'á' | 'â' | 'ã' | 'ä' | 'å' | 'ā' | 'ă' | 'ą' => 'a',
        'ç' | 'ć' | 'č' => 'c',
        'ď' => 'd',
        'è' | 'é' | 'ê' | 'ë' | 'ē' | 'ė' | 'ę' | 'ě' => 'e',
        'ğ' => 'g',
        'ì' | 'í' | 'î' | 'ï' | 'ī' | 'ı' => 'i',
        'ł' => 'l',
        'ñ' | 'ń' | 'ň' => 'n',
        'ò' | 'ó' | 'ô' | 'õ' | 'ö' | 'ø' | 'ō' | 'ő' => 'o',
        'ř' => 'r',
        'ś' | 'š' | 'ş' => 's',
        'ť' | 'ţ' => 't',
        'ù' | 'ú' | 'û' | 'ü' | 'ū' | 'ů' | 'ű' => 'u',
        'ý' | 'ÿ' => 'y',
        'ź' | 'ż' | 'ž' => 'z',
        c => c,
    }
}

/// Undo a common tag defect: text written in UTF-8 but read as Latin-1 / Windows-1252, so "Boré" became "BorÃ©".
/// Returns the repaired text, or `None` when there is nothing to repair. A text is only changed when all of it reads
/// back as valid UTF-8, so a real "Ç" or "Ä" followed by a plain letter ("Ça", "Ärger") is left alone.
pub fn fix_mojibake(s: &str) -> Option<String> {
    // A mangled character always starts with one of Â..ô: the Latin-1 view of a UTF-8 lead byte.
    if !s.chars().any(|c| ('\u{C2}'..='\u{F4}').contains(&c)) {
        return None;
    }
    let mut bytes = s.chars().map(cp1252_byte).collect::<Option<Vec<u8>>>()?;
    // "à" is C3 A0, and A0 reads as a no-break space, trimmed away at the end of a tag: "Je serai lÃ". Only after a
    // lowercase letter, so a real capital "Ã" ending a word ("IRMÃ") is kept.
    if bytes.last() == Some(&0xC3) && s.chars().rev().nth(1).is_some_and(char::is_lowercase) {
        bytes.push(0xA0);
    }
    String::from_utf8(bytes).ok()
}

/// The byte a Windows-1252 (or Latin-1) reader turned into `c`.
fn cp1252_byte(c: char) -> Option<u8> {
    Some(match c {
        '\0'..='\u{FF}' => c as u8,
        '€' => 0x80,
        '‚' => 0x82,
        'ƒ' => 0x83,
        '„' => 0x84,
        '…' => 0x85,
        '†' => 0x86,
        '‡' => 0x87,
        'ˆ' => 0x88,
        '‰' => 0x89,
        'Š' => 0x8A,
        '‹' => 0x8B,
        'Œ' => 0x8C,
        'Ž' => 0x8E,
        '‘' => 0x91,
        '’' => 0x92,
        '“' => 0x93,
        '”' => 0x94,
        '•' => 0x95,
        '–' => 0x96,
        '—' => 0x97,
        '˜' => 0x98,
        '™' => 0x99,
        'š' => 0x9A,
        '›' => 0x9B,
        'œ' => 0x9C,
        'ž' => 0x9E,
        'Ÿ' => 0x9F,
        _ => return None,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn repairs_utf8_read_as_latin1() {
        assert_eq!(fix_mojibake("Matthieu BorÃ©").as_deref(), Some("Matthieu Boré"));
        assert_eq!(fix_mojibake("VÃ©ronique Sanson").as_deref(), Some("Véronique Sanson"));
        assert_eq!(fix_mojibake("Ã‰vora").as_deref(), Some("Évora"), "É: its second byte is a Windows-1252 sign");
        assert_eq!(fix_mojibake("Iâ€™m Ready").as_deref(), Some("I’m Ready"));
        assert_eq!(fix_mojibake("CÅ“ur").as_deref(), Some("Cœur"));
        assert_eq!(fix_mojibake("Je serai lÃ").as_deref(), Some("Je serai là"), "no-break space trimmed");
        assert_eq!(fix_mojibake("lÃ\u{a0}-bas").as_deref(), Some("là-bas"));
    }

    #[test]
    fn leaves_correct_text_alone() {
        for s in ["Matthieu Boré", "Matthieu Bore", "Ça plane pour moi", "Ärger", "Noir Désir", "Björk", "Ásgeir", "IRMÃ", "SÃO PAULO", "東京", ""] {
            assert_eq!(fix_mojibake(s), None, "{s}");
        }
    }

    #[test]
    fn folds_accents() {
        let f = |s: &str| s.chars().map(fold).collect::<String>();
        assert_eq!(f("éèêë àç ñ ø ł ž"), "eeee ac n o l z");
        assert_eq!(f("abc-123"), "abc-123");
    }
}
