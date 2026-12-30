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
    "'k": 'श', '"k': 'ष', 'Lk': 'स', 'Œ': '॰', 'ñ': '॰', 'å': '0',
     '॥': '॥', 'AA': '॥', 'sas': 'ें', 'aa': 'ं', 'ZZ': 'Z',
    'K': 'ज्ञ', 'J': 'श्र', '=': 'त्र', '«': 'त्र्', 'èk': 'ध',
    '{k': 'क्ष', '{': 'क्ष्', 'Ùk': 'त्त', 'U;k': 'न्या', 'Ù': 'त्त्', 'Ÿk': 'त्त',
    'ä': 'क्त', '–': 'दृ', '—': 'कृ', 'é': 'न्न', '™': 'न्न्',
    '|': 'द्य', ')': 'द्ध', 'ê': 'ट्ट', 'ì': 'ड्ड', '}': 'द्व', 'à': 'ह्न',
    'ã': 'ह्म', 'á': 'ह्य', 'â': 'हृ', 'º': 'ह्', 'ºz': 'ह्र',
    '#': 'रु', ':': 'रू', 'ç': 'प्र', 'Ø': 'क्र', 'Ý': 'फ्र',
    'Vî': 'ट्य', 'Bî': 'ठ्य', 'Mî': 'ड्य', '<î': 'ढ्य', 'Nî': 'छ्य',
    'nz': 'द्र', 'æ': 'द्र', 'b±': 'ईं', '_`': 'ऋ', 'ô': 'ऑ', 'Vª': 'ट्र', 'Mª': 'ड्र', 'Nª': 'छ्र', 'Bª': 'ठ्र', '<ª': 'ढ्र',
    'z': '्र', 'ª': '्र', 'Ì': 'द्द', 'ð': 'द्भ',
    '¶': 'फ्', 'Q+': 'फ़', '¶+': 'फ़्', 'd+': 'क़', 'D+': 'क़्',
    '[+k': 'ख़', '[+': 'ख़्', 'x+': 'ग़', 'X+': 'ग़्', 'T+': 'ज़्',
    't+': 'ज़', 'M+': 'ड़', '<+': 'ढ़', 'j+': 'ऱ', 'u+': 'ऩ',
    'Ä': 'घ', 'Ë': 'ध्', 'Ó': 'श्', 'Ò': 'भ्', 'Ük': 'श्र', 'Ü': 'श्र्',
    'ƒ': '1', '„': '2', '…': '3', '†': '4', '‡': '5',
    'ˆ': '6', '‰': '7', 'Š': '8', '‹': '9',
    '°': '°', 'µ': '–', '¿': 'ऽ', '¥': 'ञ',
    '¦': '।', '•': 'ऽ', '©': '©', '®': '®',
    '-': '.', '&': '-', '@': '/', '$': '+', '*': '’', '^': '‘',
    '\\': '?', '~': '्', '(': ';', '!': '!',
    '¨': 'ो', '¢': 'े', 'è': 'ध्', 'Ã': 'ई', 'í': 'द्द',
    'î': '्य', 'Á': 'प्र', 'Ñ': 'कृ', '³': 'ङ', 'ß': '“', 'Þ': '”',
    'G': 'ळ',
    'Ÿ': 'त्त्', 'Uk': 'न', 'Yk': 'ल', 'Pk': 'च', 'Tk': 'ज', 'Dk': 'क',
    'Xk': 'ग', 'Ik': 'प', 'Ck': 'ब', 'Ek': 'म', 'Ok': 'व', 'Rk': 'त', '¤': 'ऽ', 'Û': '्',
})
_MAP.update((c, c) for c in '0123456789 \t\r\n\u00a0')
_CP1252 = {}
for code in range(128, 160):
    try:
        _CP1252[code] = bytes([code]).decode('cp1252')
    except UnicodeDecodeError:
        pass

_KEYS = re.compile('|'.join(re.escape(key) for key in sorted(_MAP, key=len, reverse=True)) + r'|[\s\S]')
_CONSONANT = r'[क-ह]़?'
_CLUSTER = rf'(?:{_CONSONANT}्)*{_CONSONANT}(?:्)?'
_SIGNS = 'ािीुूृॄॅॆेैॉॊोौॢॣ'
_SYLLABLE = rf'{_CLUSTER}[{_SIGNS}ंँः]*'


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
    tokens = _KEYS.findall(''.join(normalized))
    unknown = sorted({token for token in tokens if token not in _MAP})
    result = ''.join(
        '\ue000' if token == 'f' else _MAP.get(token, token)
        for token in tokens
    )
    result = re.sub(rf'\ue000(ं?)({_CLUSTER})', r'\2ि\1', result)
    result = re.sub(rf'([{_SIGNS}ंँ]+)((?:्{_CONSONANT})+)', r'\2\1', result)
    result = re.sub(rf'([ंँ]+)([{_SIGNS}]+)', r'\2\1', result)
    result = re.sub(rf'({_SYLLABLE})Z', r'र्\1', result)
    result = unicodedata.normalize('NFC', result)
    doubtful |= '\ue000' in result or 'Z' in result
    without_valid_signs = re.sub(rf'{_CONSONANT}[{_SIGNS}]', '', result)
    doubtful |= any(sign in without_valid_signs for sign in _SIGNS)
    return result.replace('\ue000', 'ि'), bool(doubtful or unknown), unknown


def to_unicode(text, font='', quotes=None):
    result, doubtful, _ = decode_legacy(text, font, quotes)
    return result, doubtful
