from contextlib import closing
from io import BytesIO
from pathlib import Path
import subprocess
import sys

from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
import pikepdf as pdf
import pytest

from zero_results import pdf as engine


def make_pdf(path, *, composite=False, rotation=0, signed=False, legacy=True, form=False,
             custom_word=None, missing_map=False, symbol=False, unmapped='', quote_shape=None, del_matches=False,
             font_name=None, bar_k=False):
    with pdf.new() as doc:
        builder = FontBuilder(1000, isTTF=True)
        chars = dict.fromkeys('Hkajr' + (custom_word or '') + ("'\"" if quote_shape else '')
                             + ('‚' if del_matches else ''))
        glyphs = ['.notdef', *chars]
        builder.setupGlyphOrder(glyphs)
        builder.setupCharacterMap({ord(c) + (0xf000 if symbol else 0): c
                                   for c in chars if c not in unmapped})
        if symbol:
            for cmap in builder.font['cmap'].tables:
                cmap.platformID, cmap.platEncID = 3, 0
            builder.font['cmap'].tables = builder.font['cmap'].tables[:1]
        outlines = {}
        for glyph in glyphs:
            pen = TTGlyphPen(None)
            if glyph != '.notdef':
                pen.moveTo((70, 0))
                pen.lineTo((450, 0))
                shape = quote_shape if glyph == '’' else glyph
                if del_matches and glyph == '\x7f':
                    shape = '‚'
                top_corner = 400 + 10 * glyphs.index(shape)
                if glyph == 'k' and bar_k:
                    pen.lineTo((450, 800))
                    pen.lineTo((70, 800))
                else:
                    pen.lineTo((top_corner, 550))
                    pen.lineTo((90, 640))
                pen.closePath()
            outlines[glyph] = pen.glyph()
        builder.setupGlyf(outlines)
        builder.setupHorizontalMetrics({g: (500, 0) for g in glyphs})
        builder.setupHorizontalHeader(ascent=800, descent=-200)
        family = font_name or 'KrutiDev010'
        builder.setupNameTable({'familyName': family, 'styleName': 'Regular',
                                'psName': family})
        builder.setupOS2()
        builder.setupPost(keepGlyphNames=False)
        buf = BytesIO()
        builder.save(buf)
        base = pdf.Name('/' + (font_name or ('CIDFont+Demo' if composite else 'KrutiDev010')))
        descriptor = pdf.Dictionary(Type=pdf.Name.FontDescriptor, FontName=base,
                                    Flags=32, FontBBox=[0, -200, 500, 800],
                                    ItalicAngle=0, Ascent=800, Descent=-200,
                                    CapHeight=650, StemV=80,
                                    FontFile2=doc.make_stream(buf.getvalue()))
        width = 2 if composite else 1
        codes = {c: glyphs.index(c) if composite else ord(c) for c in glyphs[1:]}
        mapped = {c: code for c, code in codes.items() if c not in unmapped}
        rows = ''.join(f'<{i:0{2*width}X}> <{ord(c):04X}>\n' for c, i in mapped.items())

        def encode(text):
            return ''.join(f'{codes[c]:0{width*2}X}' for c in text)

        mapping = doc.make_stream(engine._cmap(width, f'{len(mapped)} beginbfchar\n{rows}endbfchar\n'))
        if composite:
            descendant = pdf.Dictionary(
                Type=pdf.Name.Font, Subtype=pdf.Name.CIDFontType2, BaseFont=base,
                FontDescriptor=descriptor, CIDToGIDMap=pdf.Name.Identity, DW=500,
                CIDSystemInfo=pdf.Dictionary(Registry='Adobe', Ordering='Identity', Supplement=0))
            font = pdf.Dictionary(Type=pdf.Name.Font, Subtype=pdf.Name.Type0, BaseFont=base,
                                  Encoding=pdf.Name('/Identity-H'), DescendantFonts=[descendant],
                                  ToUnicode=mapping)
        else:
            font = pdf.Dictionary(Type=pdf.Name.Font, Subtype=pdf.Name.TrueType, BaseFont=base,
                                  FontDescriptor=descriptor, Encoding=pdf.Name.WinAnsiEncoding,
                                  FirstChar=0, LastChar=255, Widths=[500]*256, ToUnicode=mapping)
        if missing_map:
            del font['/ToUnicode']
        page = doc.add_blank_page(page_size=(280, 160))
        page.Rotate = rotation
        page.CropBox = [10, 10, 270, 150]
        english = pdf.Dictionary(Type=pdf.Name.Font, Subtype=pdf.Name.Type1,
                                 BaseFont=pdf.Name.Helvetica)
        resources = pdf.Dictionary(Font=pdf.Dictionary(Eng=english, Hin=doc.make_indirect(font)))
        page.Resources = resources
        content = b'BT /Eng 16 Tf 160 80 Td (English) Tj ET\n'
        if legacy:
            hindi = (f'BT /Hin 20 Tf 40 80 Td <{encode("Hk")}> Tj ET\n'
                     f'BT /Hin 20 Tf 60 80 Td <{encode("kjr")}> Tj ET\n'
                     f'BT /Hin 20 Tf 124 80 Td <{encode("Hkk")}> Tj ET\n').encode()
            if custom_word is not None:
                hindi = f'BT /Hin 20 Tf 40 80 Td <{encode(custom_word)}> Tj ET\n'.encode()
            if form:
                obj = doc.make_stream(hindi, Type=pdf.Name.XObject, Subtype=pdf.Name.Form,
                                      BBox=[0, 0, 280, 160], Resources=resources)
                page.Resources = pdf.Dictionary(Font=pdf.Dictionary(Eng=english),
                                                XObject=pdf.Dictionary(Form=obj))
                content = b'/Form Do\n' + content
            else:
                content = hindi + content
        page.Contents = doc.make_stream(content)
        doc.docinfo['/Title'] = 'Fixture'
        if signed:
            sig = doc.make_indirect(pdf.Dictionary(Type=pdf.Name.Sig, ByteRange=[0, 1, 2, 3],
                                                   Contents=pdf.String('fake')))
            field = pdf.Dictionary(FT=pdf.Name.Sig, T='Signature', V=sig)
            doc.Root.AcroForm = pdf.Dictionary(Fields=[doc.make_indirect(field)])
        doc.save(path)


@pytest.mark.parametrize(('composite', 'rotation', 'form'), [
    (False, 0, False), (True, 0, False), (True, 90, True),
])
def test_repair(tmp_path, composite, rotation, form):
    src, dst = tmp_path/'in.pdf', tmp_path/'out.pdf'
    make_pdf(src, composite=composite, rotation=rotation, form=form)
    assert [(word.text, word.legacy) for word in engine.read_words(src)[0]] == [
        ('Hkkjr', True), ('Hkk', True), ('English', False),
    ]
    assert engine.find(src, 'Hkkjr') == 1
    report = engine.repair(src, dst)
    assert report['words_repaired'] == 2
    assert report['fonts_repaired'] == 1
    assert report['pixels_differing'] == [0]
    assert engine.find(dst, 'Hkkjr') == 0
    assert engine.find(dst, 'भारत') == 1
    assert engine.find(dst, 'भारत भा') == 1
    assert engine.find(dst, 'English') == 1
    out = subprocess.check_output(['pdftotext', '-enc', 'UTF-8', str(dst), '-'], text=True)
    assert 'भारत' in out and 'English' in out and 'Hkkjr' not in out
    with pdf.open(dst) as doc:
        assert str(doc.docinfo['/Title']) == 'Fixture'


def test_clean_and_signed(tmp_path):
    src, dst = tmp_path/'in.pdf', tmp_path/'out.pdf'
    make_pdf(src, legacy=False)
    assert engine.repair(src, dst)['fonts_repaired'] == 0
    assert not dst.exists()
    make_pdf(src, signed=True)
    with pytest.raises(ValueError, match='signature'):
        engine.repair(src, dst)
    assert not dst.exists()
    assert 'signature' in engine.repair(src, dst, force=True)
    with pytest.raises(ValueError, match='overwrite'):
        engine.repair(src, src)


@pytest.mark.skipif(sys.platform != 'darwin', reason='Requires macOS PDFKit')
def test_pdfkit_search(tmp_path):
    src, dst = tmp_path/'in.pdf', tmp_path/'out.pdf'
    make_pdf(src)
    assert engine.repair(src, dst)['pixels_differing'] == [0]
    script = tmp_path/'search.js'
    script.write_text("""
ObjC.import('Quartz');
function run(argv) {
    const document = $.PDFDocument.alloc.initWithURL($.NSURL.fileURLWithPath(argv[0]));
    return Number(document.findStringWithOptions($(argv[1]), 0).count);
}
""")
    result = subprocess.check_output(
        ['osascript', '-l', 'JavaScript', str(script), str(dst), 'भारत'],
        text=True, timeout=30,
    )
    assert result.strip() == '1'


def test_overlay_font_metrics_and_outline(tmp_path):
    from fontTools.ttLib import TTFont

    src, dst = tmp_path/'in.pdf', tmp_path/'out.pdf'
    make_pdf(src)
    engine.repair(src, dst)
    with pdf.open(dst) as document:
        descriptor = document.pages[0].Resources.Font.ZR.DescendantFonts[0].FontDescriptor
        assert descriptor.Descent == -200
        with TTFont(BytesIO(descriptor.FontFile2.read_bytes())) as font:
            assert font['hhea'].descent == font['OS/2'].sTypoDescender == -200
            assert font['OS/2'].usWinDescent == 200
            glyph = font['glyf'][font.getBestCmap()[ord('भ')]]
            assert glyph.numberOfContours == 1
            assert glyph.yMax > glyph.yMin
    with closing(engine.pdfium.PdfDocument(dst)) as document, closing(document[0]) as page:
        with closing(page.get_textpage()) as text, closing(text.search('भारत')) as search:
            start, count = search.get_next()
            assert text.count_rects(start, count) == 1
            _, bottom, _, top = text.get_rect(0)
            assert top - bottom > 1


@pytest.mark.parametrize(('straight', 'expected'), [("'", 'श्यक'), ('"', 'ष्यक')])
def test_curly_outline_controls_conversion(tmp_path, straight, expected):
    src, dst = tmp_path/'in.pdf', tmp_path/'out.pdf'
    make_pdf(src, composite=True, custom_word='’;d', quote_shape=straight)
    report = engine.repair(src, dst)
    assert report['pixels_differing'] == [0]
    assert report['words_repaired'] == 1
    assert report['doubtful_words'] == []
    assert report['quote_evidence'][0]['straight'] == straight
    assert engine.find(dst, expected) == 1


@pytest.mark.parametrize('symbol', [False, True])
def test_identity_h_recovers_codes_from_cmap(tmp_path, symbol):
    src, dst = tmp_path/'in.pdf', tmp_path/'out.pdf'
    make_pdf(src, composite=True, missing_map=True, symbol=symbol)
    report = engine.repair(src, dst)
    assert report['words_repaired'] == 2
    assert report['words_unrepaired'] == 0
    assert report['pixels_differing'] == [0]
    assert engine.find(dst, 'भारत') == 1


def test_unknown_glyph_leaves_whole_word_unrepaired(tmp_path):
    src, dst = tmp_path/'in.pdf', tmp_path/'out.pdf'
    make_pdf(src, composite=True, custom_word='Hkkjr', missing_map=True, unmapped='j')
    report = engine.repair(src, dst)
    assert report['words_repaired'] == 0
    assert report['words_unrepaired'] == 1
    assert 'Unidentified glyph' in report['unrepaired_words'][0]['reason']
    assert report['pixels_differing'] == [0]
    assert engine.find(dst, 'भारत') == 0


def test_identity_h_recovers_outline_from_peer_subset(tmp_path):
    src, dst = tmp_path/'in.pdf', tmp_path/'out.pdf'
    make_pdf(src, composite=True, missing_map=True, unmapped='j')
    peer = tmp_path/'peer.pdf'
    make_pdf(peer, composite=True)
    with pdf.open(peer) as reference, pdf.open(src, allow_overwriting_input=True) as target:
        source_font = reference.pages[0].Resources.Font.Hin
        source_font.BaseFont = pdf.Name('/ABCDEF+KrutiDev010')
        target.pages[0].Resources.Font.Peer = target.copy_foreign(source_font)
        target.save(src)
    report = engine.repair(src, dst)
    assert report['words_repaired'] == 2
    assert report['words_unrepaired'] == 0
    assert report['pixels_differing'] == [0]
    assert engine.find(dst, 'भारत') == 1


def test_unmatched_curly_does_not_use_default_when_straight_glyphs_exist(tmp_path):
    src, dst = tmp_path/'in.pdf', tmp_path/'out.pdf'
    make_pdf(src, composite=True, custom_word='’;d', quote_shape='’')
    report = engine.repair(src, dst)
    assert report['words_repaired'] == 0
    assert report['words_unrepaired'] == 1
    assert report['unrepaired_words'][0]['unknown_characters'] == ['’']
    assert 'no unique straight-outline match' in report['unrepaired_words'][0]['reason']
    assert engine.find(src, '’;d') == engine.find(dst, '’;d') == 1  # an unread word keeps its old text


def test_curly_matches_straight_outline_from_peer_subset(tmp_path):
    src, dst, peer = (tmp_path / name for name in ('in.pdf', 'out.pdf', 'peer.pdf'))
    make_pdf(src, composite=True, custom_word='’;d', unmapped='"', quote_shape='"')
    make_pdf(peer, composite=True, custom_word='’;d', quote_shape='"')
    with pdf.open(peer) as reference, pdf.open(src, allow_overwriting_input=True) as target:
        source_font = reference.pages[0].Resources.Font.Hin
        source_font.BaseFont = pdf.Name('/ABCDEF+KrutiDev010')
        target.pages[0].Resources.Font.Peer = target.copy_foreign(source_font)
        target.save(src)
    report = engine.repair(src, dst)
    assert report['words_unrepaired'] == 0
    assert report['doubtful_words'] == []
    assert report['quote_evidence'][0]['straight'] == '"'
    assert engine.find(dst, 'ष्यक') == 1


@pytest.mark.parametrize(('stored', 'outline_matches', 'expected'), [
    ('y\x7f', True, 'लॉ'),
    ('y\x7f', False, None),
    ('v\x7f', True, None),
])
def test_del_requires_matching_outline_and_preceding_consonant(
    tmp_path, stored, outline_matches, expected,
):
    src, dst = tmp_path / 'source.pdf', tmp_path / 'repaired.pdf'
    make_pdf(src, composite=True, custom_word=stored, del_matches=outline_matches)
    report = engine.repair(src, dst)
    assert report['status'] == 'Repaired'
    assert not any(report['pixels_differing'])
    if expected:
        assert report['words_unrepaired'] == 0
        assert engine.find(dst, expected) == 1
    else:
        assert report['words_repaired'] == 0
        assert report['unrepaired_words'][0]['stored_text'] == stored
        assert report['unrepaired_words'][0]['unknown_characters'] == ['\x7f']


def test_null_unicode_from_pdfium_leaves_word_unrepaired(tmp_path):
    src, dst = tmp_path / 'source.pdf', tmp_path / 'repaired.pdf'
    make_pdf(src, composite=True, custom_word='y\0')
    report = engine.repair(src, dst)
    assert report['words_repaired'] == 0
    assert report['unrepaired_words'][0]['stored_text'] == 'y�'
    assert report['unrepaired_words'][0]['unknown_characters'] == ['�']


@pytest.mark.parametrize('bar', [True, False])
def test_word_detection_accumulates_across_pages(tmp_path, bar):
    src, dst = tmp_path / 'source.pdf', tmp_path / 'repaired.pdf'
    make_pdf(src, custom_word='esa gS dks vkSj', font_name='ABCDEE+Font12', bar_k=bar)
    with pdf.open(src, allow_overwriting_input=True) as doc:
        resources = doc.pages[0].Resources
        for i, words in enumerate(('esa gS', 'dks vkSj')):
            page = doc.pages[0] if not i else doc.add_blank_page()
            page.Resources = resources
            page.Contents = doc.make_stream(f'BT /Hin 16 Tf 40 80 Td ({words}) Tj ET'.encode())
        doc.save(src)
    report = engine.repair(src, dst)
    row = next(row for row in report['font_evidence'] if row['font'].endswith('Font12'))
    assert row['distinct'] == 4
    assert row['k_bar'] is bar
    assert row['method'] == ('words' if bar else None)
    assert dst.exists() is bar
    if bar:
        assert engine.find(dst, 'में है') == 1
        assert engine.find(dst, 'को और') == 1


def test_short_codes_and_english_majority_are_rejected():
    from collections import Counter

    assert engine._word_evidence(Counter('ds dk ij ls dh esa'.split()))[:2] == (1, 1)
    words = Counter('esa gS dks vkSj report table document page number'.split())
    assert engine._word_evidence(words) == (4, 4, 4/9, True)
    assert engine._word_evidence(Counter('esa gS dks vkSj 123 456 789 0 1'.split()))[-1]
    assert engine._word_evidence(Counter('esa gS dks vkSj यह एक हिंदी का वाक्य'.split()))[-1]


@pytest.mark.parametrize('heading', ['Hkkjr', 'Hkkjru'])
def test_small_font_can_match_five_used_letter_outlines(tmp_path, heading):
    named, source, output = (tmp_path / name for name in ('named.pdf', 'in.pdf', 'out.pdf'))
    make_pdf(named, custom_word='Hkkjru', bar_k=True)
    make_pdf(source, custom_word=heading, font_name='F1', bar_k=True)
    with pdf.open(named) as reference, pdf.open(source, allow_overwriting_input=True) as doc:
        doc.pages[0].Resources.Font.Peer = doc.copy_foreign(reference.pages[0].Resources.Font.Hin)
        doc.pages[0].contents_add(b'BT /Peer 16 Tf 40 40 Td (Hkkjr) Tj ET', prepend=False)
        doc.save(source)
    report = engine.repair(source, output)
    assert {row['font']: row['method'] for row in report['font_evidence']} == {
        'KrutiDev010': 'name', 'F1': 'shapes' if heading.endswith('u') else None,
        'Helvetica': None,
    }
    assert engine.find(output, 'भारतन') == int(heading.endswith('u'))


@pytest.mark.parametrize(('name', 'query', 'method'), [
    ('esic', 'ऊपरी आयु', 'words'),
    ('upvet', 'विश्वविद्यालय', 'bitmap'),
])
def test_holdout_regression(tmp_path, name, query, method):
    from pathlib import Path

    source = Path(__file__).resolve().parents[2] / 'holdout' / f'{name}.pdf'
    if not source.is_file():
        pytest.skip('Local holdout fixtures are unavailable')
    output = tmp_path / 'output.pdf'
    report = engine.repair(source, output)
    assert not any(report['pixels_differing'])
    assert engine.find(output, query)
    if name == 'esic':
        row = next(row for row in report['font_evidence'] if row['font'].endswith('+Kundli'))
        assert row['method'] == method
        assert engine.find(output, 'रिक्तियाँ')
        assert engine.find(output, 'ऑफ')
    else:
        assert any(item['method'] == method for item in report['quote_evidence'])


@pytest.mark.parametrize(('name', 'page', 'checks'), [
    ('consumer', 2, [('मांग', 117, 505, 132, 518),
                     ('(आवर्ती)', 197, 196, 226, 209),
                     ('अनमुानŌ म¤', 176, 251, 205, 263),
                     ('łपए', 234, 251, 248, 263),
                     ('वषª', 117, 102, 127, 114),
                     ('खचª', 189, 102, 202, 114),
                     ('िदखाने', 230, 102, 249, 114)]),
    ('egaz26', 1, [('प्राजधकार से प्रकाजित', 258, 455, 337, 467),
                   ('रेल', 273, 370, 288, 383)]),
    ('csjmu', 1, [('मूल्यांकन', 483, 539, 520, 556)]),
    ('crpf', 3, [('ज़ुल्फ़िकार', 73, 592, 119, 608)]),
    ('karauli', 1, [('कार्यों', 117, 624, 142, 640)]),
    ('school', 2, [('Write', 20, 0, 585, 840), ('में', 20, 0, 585, 840)]),
])
def test_fourth_regressions(tmp_path, name, page, checks):
    source = Path(__file__).resolve().parents[2] / 'fourth' / f'{name}.pdf'
    if not source.is_file():
        pytest.skip('Local fourth fixtures are unavailable')
    output = tmp_path / 'output.pdf'
    assert not any(engine.repair(source, output, force=True)['pixels_differing'])
    with (closing(engine.pdfium.PdfDocument(output)) as document,
          closing(document[page - 1]) as pdf_page, closing(pdf_page.get_textpage()) as text):
        for expected, *box in checks:
            assert expected in text.get_text_bounded(*box)


def test_bitmap_agrees_with_all_locally_verified_quotes():
    from pathlib import Path
    from zero_results.shapes import quote_shape

    root = Path(__file__).resolve().parents[2]
    paths = [path for folder in ('test-pdfs', 'holdout') for path in (root / folder).glob('*.pdf')]
    if not paths:
        pytest.skip('Local quote fixtures are unavailable')
    verified = 0
    for path in paths:
        with pdf.open(path) as doc:
            groups = {}
            aliases = engine._font_aliases(doc)
            for font in doc.objects:
                if not isinstance(font, pdf.Dictionary) or font.get('/Type') != pdf.Name.Font:
                    continue
                family = next(filter(None, (engine.legacy_family(aliases.get(name, name))
                                            for name in engine._font_names(font))), '')
                if family:
                    entries = engine._unicode_entries(font.ToUnicode) if '/ToUnicode' in font else {}
                    groups.setdefault(family, []).append(engine._embedded_outlines(font, family, entries))
            for peers in groups.values():
                for outlines in peers:
                    for curly, (straight, _, method) in engine._quote_map(outlines, peers).items():
                        if method == 'outlines':
                            shapes = engine._shapes_for(outlines, curly)
                            for shape in shapes:
                                assert quote_shape([shape])[0] == straight, (path, curly)
                                verified += 1
    assert verified >= 40
