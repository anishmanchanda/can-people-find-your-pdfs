import unicodedata

import pytest

from zero_results.legacy import decode_legacy, invalid_hindi, is_legacy_font, to_unicode


@pytest.mark.parametrize(('stored', 'expected'), [
    ('v', 'अ'), ('vk', 'आ'), ('b', 'इ'), ('bZ', 'ई'), ('m', 'उ'),
    ('mQ', 'ऊ'), ('Å', 'ऊ'), ('_', 'ऋ'), (',', 'ए'), (',s', 'ऐ'),
    ('vks', 'ओ'), ('vkS', 'औ'), ('v‚', 'ऑ'), ('vkW', 'ऑ'),
    ('d', 'क'), ('[k', 'ख'), ('x', 'ग'), ('?k', 'घ'), ('³', 'ङ'),
    ('p', 'च'), ('N', 'छ'), ('t', 'ज'), ('>', 'झ'), ('>k', 'झा'), ('>kj[k.M', 'झारखण्ड'), ('¥', 'ञ'),
    ('V', 'ट'), ('B', 'ठ'), ('M', 'ड'), ('<', 'ढ'), ('.k', 'ण'),
    ('r', 'त'), ('Fk', 'थ'), ('n', 'द'), ('/k', 'ध'), ('u', 'न'),
    ('i', 'प'), ('Q', 'फ'), ('c', 'ब'), ('Hk', 'भ'), ('e', 'म'),
    (';', 'य'), ('j', 'र'), ('y', 'ल'), ('o', 'व'), ("'k", 'श'),
    ('"k', 'ष'), ('l', 'स'), ('g', 'ह'),
    ('{k', 'क्ष'), ('=', 'त्र'), ('K', 'ज्ञ'), ('J', 'श्र'), ('|', 'द्य'),
    (')', 'द्ध'), ('ê', 'ट्ट'), ('ì', 'ड्ड'), ('}', 'द्व'), ('ã', 'ह्म'),
    ('á', 'ह्य'), ('ºz', 'ह्र'), ('#', 'रु'), (':', 'रू'), ('â', 'हृ'),
    ('—', 'कृ'), ('–', 'दृ'), ('Ùk', 'त्त'), ('ä', 'क्त'), ('ç', 'प्र'),
    ('Ø', 'क्र'), ('Ý', 'फ्र'), ('Vª', 'ट्र'), ('Mª', 'ड्र'),
    ('M+', 'ड़'), ('<+', 'ढ़'), ('d+', 'क़'), ('[+k', 'ख़'),
    ('x+', 'ग़'), ('t+', 'ज़'), ('Q+', 'फ़'), ('da', 'कं'),
    ('g¡', 'हँ'), ('nq%', 'दुः'), ('d‚', 'कॉ'), ('¿', 'ऽ'),
    ('A', '।'), (']', ','), ('¼d½¾', '(क)='), ('ßdÞ', '“क”'),
    ('1234567890', '1234567890'), ('Hkkjr', 'भारत'),
    ('fLFkfr', 'स्थिति'), ('dk;Z', 'कार्य'), ('vkfFkZd', 'आर्थिक'),
    ('ekxZa', 'मार्गं'), ('ugha', 'नहीं'), ('ifjokj', 'परिवार'),
    ('dks', 'को'), ('dkS', 'कौ'), ('ds', 'के'), ('dS', 'कै'),
    ('dq', 'कु'), ('dw', 'कू'), ('d`', 'कृ'), ('eas', 'में'),
    ('xksfoUn', 'गोविन्द'), ('iz/kkukpk;Z', 'प्रधानाचार्य'),
    ('vH;kl', 'अभ्यास'), ('fo|ky;', 'विद्यालय'), ('foKku', 'विज्ञान'),
    ('L=k', 'स्त्रा'), ('ñ', '॰'),
    ('„f"V', 'दृष्टि'), ('\x84f"V', 'दृष्टि'),
    ('ea«kky;', 'मंत्रालय'), ('«d', 'त्र्क'), ('v©j', 'और'),
    ('M‚å', 'डॉ॰'), ('lf™kfgr', 'सन्निहित'),
    ('dk;kZsa', 'कार्यों'), ('T+kqfYQ+dkj', 'ज़ुल्फ़िकार'),
    ('%', ':'), ('%&', ':-'), ('%%', '::'),
])
def test_conversion(stored, expected):
    assert to_unicode(stored) == (unicodedata.normalize('NFC', expected), False)


@pytest.mark.parametrize('stored', ['☃', 'k', 'f', 'dkh', 'Z', 'vksk', 'a', 'Dq'])
def test_doubtful(stored):
    assert to_unicode(stored)[1]


@pytest.mark.parametrize('text', ['िदखाने', '(ंक)', 'क्ू', 'काे', 'का़', '़क', 'अः'])
def test_invalid_hindi_marks(text):
    assert invalid_hindi(text) == (text != 'अः')


@pytest.mark.parametrize('name', ['Kruti Dev 010', 'ABCDEE+KrutiDev500-Bold', '/DEV-LYS 010'])
def test_font_names(name):
    assert is_legacy_font(name)


def test_ordinary_font():
    assert not is_legacy_font('Calibri')


@pytest.mark.parametrize(('stored', 'expected'), [
    ('xqzi', 'ग्रुप'), ('xzqi', 'ग्रुप'), ('dah', 'कीं'),
    ('xaqzi', 'ग्रुंप'), ('xq~j~;i', 'ग्र्युप'),
    ('ea¢', 'में'), ('e¡s', 'मेँ'), ('e%s', 'मेः'), ('dafMdkvkas', 'कंडिकाओं'),
    ('bdkb;k¡', 'इकाइयाँ'), ('bdkb;kWa', 'इकाइयॉं'), ('bdkb;kaW', 'इकाइयॉं'),
    ('dka¢', 'कों'), ('dkaS', 'कौं'), ('vak', 'आं'), ('vaks', 'ओं'),
    ('vakS', 'औं'), (',as', 'ऐं'), ('dk+a', 'क़ां'),
    ('dkaz', 'क्रां'), ('dka+z', 'क़्रां'), ('Lak;kstd', 'संयोजक'),
])
def test_misplaced_signs(stored, expected):
    assert to_unicode(stored) == (expected, False)


@pytest.mark.parametrize(('font', 'stored', 'expected'), [
    ('DevLys 010', 'vko’;drk', 'आवश्यकता'),
    ('DevLys 010', 'f’k{kk', 'शिक्षा'),
    ('DevLys 010', 'vkns\u0092k', 'आदेश'),
    ('Kruti Dev 010', '’;d', 'ष्यक'),
    ('Kruti Dev 010', 'if”peh', 'पश्चिमी'),
    ('DevLys 010', '”;d', 'ष्यक'),
])
def test_doubtful_family_defaults(font, stored, expected):
    assert to_unicode(stored, font) == (expected, True)


@pytest.mark.parametrize('quote', '‘’“”')
def test_outline_choice_overrides_default(quote):
    assert to_unicode(quote + ';d', 'DevLys010', {quote: '"'}) == ('ष्यक', False)


@pytest.mark.parametrize('char', ['\x7f', '☃', 'ƒ', '…', '†', '‡', 'ˆ', '‰', 'Š', '‹'])
def test_unverified_code_is_preserved_and_reported(char):
    assert decode_legacy('y' + char) == ('ल' + char, True, [char])


def test_nasal_between_half_glyph_and_finishing_stroke_is_doubtful_midword():
    assert to_unicode('çkjHak') == ('प्रारभं', True)
