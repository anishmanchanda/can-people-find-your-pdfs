import re
import unicodedata


def is_legacy_font(name):
    return bool(re.search(r'krutidev|devlys', re.sub(r'[^a-z]', '', name.lower())))


_MAP = dict(zip(
    """v b m Å , _ d [ x ? p N t > ´ V B M < . r F n / u i Q c H e ; j y o ' " l g""".split(),
    "अ इ उ ऊ ए ऋ क ख् ग घ् च छ ज झ ञ ट ठ ड ढ ण् त थ् द ध् न प फ ब भ् म य र ल व श् ष् स ह".split(),
    strict=True,
))
_MAP.update(zip(
    "D X P T R U I C E Y O L S s k h q w ` sS a ¡ % W ‚ · A ] ¼ ½ ¾".split(),
    "क् ग् च् ज् त् न् प् ब् म् ल् व् स् ै े ा ी ु ू ृ ै ं ँ ः ॅ ॉ ऽ । , ( ) =".split(),
    strict=True,
))
_MAP.update({
    'vk': 'आ', 'vks': 'ओ', 'vkS': 'औ', 'v‚': 'ऑ', 'vkW': 'ऑ', 'v‚k': 'ऑ', ',s': 'ऐ', 'bZ': 'ई', 'mQ': 'ऊ',
    'ks': 'ो', 'kS': 'ौ', 'kW': 'ॉ', 'k‚': 'ॉ', 'kas': 'ों', 'kaS': 'ौं', 'as': 'ें', 'aS': 'ैं',
    'f': 'ि', 'Z': 'Z', '+': '़', 'ha': 'ीं', 'Ç': 'िं', 'É': 'र्\ue000ं', 'Æ': 'र्\ue000', '±': 'Zं', 'Ê': 'ीZ',
    'Fk': 'थ', 'Hk': 'भ', '[k': 'ख', '?k': 'घ',
    '.k': 'ण', '/k': 'ध',
    "'k": 'श', '"k': 'ष', 'Lk': 'स', 'Œ': '॰', 'ñ': '॰', 'å': '॰',
     '॥': '॥', 'AA': '॥', 'sas': 'ें', 'aa': 'ं', 'ZZ': 'Z',
    'K': 'ज्ञ', 'J': 'श्र', '=': 'त्र', '«': 'त्र्', '«k': 'त्र', 'èk': 'ध',
    '{k': 'क्ष', '{': 'क्ष्', 'Ùk': 'त्त', 'U;k': 'न्या', 'Ù': 'त्त्', 'Ÿk': 'त्त',
    'ä': 'क्त', '–': 'दृ', '—': 'कृ', 'é': 'न्न', '™': 'न्न्', '™k': 'न्न',
    '|': 'द्य', ')': 'द्ध', 'ê': 'ट्ट', 'ì': 'ड्ड', '}': 'द्व', 'à': 'ह्न',
    'ã': 'ह्म', 'á': 'ह्य', 'â': 'हृ', 'º': 'ह्', 'ºz': 'ह्र',
    '#': 'रु', ':': 'रू', 'ç': 'प्र', 'Ø': 'क्र', 'Ý': 'फ्र',
    'Vî': 'ट्य', 'Bî': 'ठ्य', 'Mî': 'ड्य', '<î': 'ढ्य', 'Nî': 'छ्य',
    'nz': 'द्र', 'æ': 'द्र', 'b±': 'ईं', '_`': 'ऋ', 'ô': 'ऑ', 'Vª': 'ट्र', 'Mª': 'ड्र', 'Nª': 'छ्र', 'Bª': 'ठ्र', '<ª': 'ढ्र',
    'z': '्र', 'ª': '्र', 'Ì': 'द्द', 'ð': 'द्भ',
    '¶': 'फ्', 'Q+': 'फ़', '¶+': 'फ़्', 'd+': 'क़', 'D+': 'क़्',
    '[+k': 'ख़', '[+': 'ख़्', 'x+': 'ग़', 'X+': 'ग़्', 'T+': 'ज़्',
    't+': 'ज़', 'T+k': 'ज़', 'M+': 'ड़', '<+': 'ढ़', 'j+': 'ऱ', 'u+': 'ऩ',
    'Ä': 'घ', 'Ë': 'ध्', 'Ó': 'श्', 'Ò': 'भ्', 'Ük': 'श्र', 'Ü': 'श्र्',
    '„': 'दृ',
    '°': '°', 'µ': '–', '¿': 'ऽ', '¥': 'ञ',
    '¦': '।', '•': 'ऽ', '©': 'ौ', 'v©': 'औ', '®': '®',
    '-': '.', '&': '-', '@': '/', '$': '+', '*': '’', '^': '‘',
    '\\': '?', '~': '्', '(': ';', '!': '!',
    '¨': 'ो', '¢': 'े', 'è': 'ध्', 'Ã': 'ई', 'í': 'द्द',
    'î': '्य', 'Á': 'प्र', 'Ñ': 'कृ', '³': 'ङ', 'ß': '“', 'Þ': '”',
    'G': 'ळ',
    'Ÿ': 'त्त्', 'Uk': 'न', 'Yk': 'ल', 'Pk': 'च', 'Tk': 'ज', 'Dk': 'क',
    'Xk': 'ग', 'Ik': 'प', 'Ck': 'ब', 'Ek': 'म', 'Ok': 'व', 'Rk': 'त', '¤': 'ऽ', 'Û': '्',
})
VERIFIED_DEL = '\ue10d'
_MAP[VERIFIED_DEL] = VERIFIED_DEL
_MAP.update((c, c) for c in '0123456789 \t\r\n\u00a0')
_CP1252 = {}
for code in range(128, 160):
    try:
        _CP1252[code] = bytes([code]).decode('cp1252')
    except UnicodeDecodeError:
        pass

# Some half glyphs take a trailing k to finish the consonant. The
# nasal or breath mark can be stored before that finishing stroke.
_HALF_FORMS = ''.join(
    key for key, value in _MAP.items()
    if len(key) == 1 and value.endswith('्') and key + 'k' in _MAP
)
_SPLIT_HALF_FORM = re.compile(rf'([{re.escape(_HALF_FORMS)}])([a¡%]+)k')

_KEYS = re.compile('|'.join(re.escape(key) for key in sorted(_MAP, key=len, reverse=True)) + r'|[\s\S]')
_CONSONANT = r'[क-ह]़?'
_CLUSTER = rf'(?:{_CONSONANT}्)*{_CONSONANT}(?:्)?'
_SIGNS = 'ािीुूृॄॅॆेैॉॊोौॢॣ'
_FINAL_MARKS = 'ंँः'
_MARKS = _SIGNS + _FINAL_MARKS + '़'
_DEPENDENT_VOWELS = _SIGNS + 'ऺऻॎॏॕॖॗ'
_INVALID_HINDI = re.compile(
    rf'^[\W_]*?(?=[{_DEPENDENT_VOWELS}{_FINAL_MARKS}ऀ़्॑-॔])'
    rf'|्[{_DEPENDENT_VOWELS}]|[{_DEPENDENT_VOWELS}][{_DEPENDENT_VOWELS}़]'
)
_SYLLABLE = rf'{_CLUSTER}[{_SIGNS}{_FINAL_MARKS}]*'
_MARK_SEQUENCE = re.compile(rf'([अ-औक-ह])([{_MARKS}]+)')
_COMBINED_VOWELS = {
    'ाे': 'ो', 'ाै': 'ौ', 'ाॅ': 'ॉ',
    'अाे': 'ओ', 'अाै': 'औ', 'अो': 'ओ', 'अौ': 'औ',
    'अा': 'आ', 'आे': 'ओ', 'आै': 'औ', 'एे': 'ऐ',
}
_VOWEL_PAIRS = re.compile('|'.join(_COMBINED_VOWELS))


def _order_marks(match):
    base, marks = match.groups()
    nukta = ''.join(mark for mark in marks if mark == '़')
    vowels = ''.join(mark for mark in marks if mark in _SIGNS)
    finals = ''.join(mark for mark in marks if mark in _FINAL_MARKS)
    return _VOWEL_PAIRS.sub(lambda pair: _COMBINED_VOWELS[pair[0]],
                            base + nukta + vowels) + finals


def invalid_hindi(text):
    return bool(_INVALID_HINDI.search(text))


CURLY_QUOTES = '‘’“”'


def legacy_family(name):
    name = re.sub(r'[^a-z0-9]', '', re.sub(r'^[A-Z]{6}\+', '', name).lower())
    match = re.search(r'(krutidev|devlys)([0-9]*)', name)
    return match.group() if match else ''


def quote_defaults(font):
    family = legacy_family(font)
    if family.startswith('devlys'):
        return {'’': "'", '”': '"'}
    if family.startswith('krutidev'):
        return {'’': '"', '”': "'"}
    return {}


def decode_legacy(text, font='', quotes=None):
    text = text.translate(_CP1252)
    defaults = quote_defaults(font)
    quotes = quotes or {}
    doubtful = False
    normalized = []
    for char in text:
        if char in CURLY_QUOTES:
            replacement = quotes.get(char, defaults.get(char))
            if replacement is not None:
                doubtful |= char not in quotes
                char = replacement
        normalized.append(char)
    normalized = ''.join(normalized)
    if 'kundli' in font.lower():
        # Kundli overlays ÿ on m to draw ऊ. Its free-standing upper arc is
        # nasal, while the same arc in vkW forms the independent vowel ऑ.
        normalized = re.sub(r'vkW|mÿ|Wa?', lambda m: {
            'vkW': 'vkW', 'mÿ': 'Å', 'W': '¡', 'Wa': '¡',
        }[m[0]], normalized)
    # A mark interrupting a half form can also be drawn over the preceding
    # syllable. Flag the result when there is a preceding glyph to review.
    doubtful |= any(match.start() and normalized[match.start() - 1] in _MAP
                    for match in _SPLIT_HALF_FORM.finditer(normalized))
    tokens = _KEYS.findall(_SPLIT_HALF_FORM.sub(r'\g<1>k\g<2>', normalized))
    unknown = sorted({token for token in tokens if token not in _MAP})
    result = ''.join(
        '\ue000' if token == 'f' else _MAP.get(token, token)
        for token in tokens
    )
    result = re.sub(rf'({_CONSONANT}){VERIFIED_DEL}', r'\g<1>ॉ', result)
    if VERIFIED_DEL in result:
        unknown = sorted({*unknown, '\x7f'})
        result = result.replace(VERIFIED_DEL, '\x7f')
    result = re.sub(rf'\ue000([{_FINAL_MARKS}]*)({_CLUSTER})', r'\2ि\1', result)
    result = re.sub(rf'([{_SIGNS}{_FINAL_MARKS}]+)(़)', r'\2\1', result)
    result = re.sub(rf'([{_SIGNS}{_FINAL_MARKS}]+)((?:्{_CONSONANT})+)', r'\2\1', result)
    result = _MARK_SEQUENCE.sub(_order_marks, result)
    result = re.sub(rf'({_SYLLABLE})Z', r'र्\1', result)
    result = _MARK_SEQUENCE.sub(_order_marks, result)
    # Authors also use the visarga glyph as a leading or standalone colon.
    result = re.sub(r'^([^\w]*?)(ः+)', lambda m: m[1] + ':' * len(m[2]), result)
    doubtful |= '\ue000' in result or 'Z' in result
    result = unicodedata.normalize('NFC', result.replace('\ue000', 'ि'))
    without_valid_signs = re.sub(rf'{_CONSONANT}[{_SIGNS}]', '', result)
    doubtful |= any(sign in without_valid_signs for sign in _SIGNS)
    return result, bool(doubtful or unknown or invalid_hindi(result)), unknown


def to_unicode(text, font='', quotes=None):
    result, doubtful, _ = decode_legacy(text, font, quotes)
    return result, doubtful
