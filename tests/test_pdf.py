from io import BytesIO
import subprocess

from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
import pikepdf as pdf
import pytest

from zero_results import pdf as engine


def make_pdf(path, *, composite=False, rotation=0, signed=False, legacy=True, form=False):
    with pdf.new() as doc:
        builder = FontBuilder(1000, isTTF=True)
        chars = ' Hkajr'
        glyphs = ['.notdef', *chars.replace(' ', '')]
        builder.setupGlyphOrder(glyphs)
        builder.setupCharacterMap({ord(c): c for c in chars if c != ' '})
        outlines = {}
        for glyph in glyphs:
            pen = TTGlyphPen(None)
            if glyph != '.notdef':
                pen.moveTo((70, 0))
                pen.lineTo((450, 0))
                pen.lineTo((400, 550))
                pen.lineTo((90, 640))
                pen.closePath()
            outlines[glyph] = pen.glyph()
        builder.setupGlyf(outlines)
        builder.setupHorizontalMetrics({g: (500, 0) for g in glyphs})
        builder.setupHorizontalHeader(ascent=800, descent=-200)
        builder.setupNameTable({'familyName': 'KrutiDev010', 'styleName': 'Regular',
                                'psName': 'KrutiDev010'})
        builder.setupOS2()
        builder.setupPost()
        buf = BytesIO()
        builder.save(buf)
        base = pdf.Name('/CIDFont+Demo' if composite else '/KrutiDev010')
        descriptor = pdf.Dictionary(Type=pdf.Name.FontDescriptor, FontName=base,
                                    Flags=32, FontBBox=[0, -200, 500, 800],
                                    ItalicAngle=0, Ascent=800, Descent=-200,
                                    CapHeight=650, StemV=80,
                                    FontFile2=doc.make_stream(buf.getvalue()))
        width = 2 if composite else 1
        codes = {c: glyphs.index(c) if composite else ord(c) for c in glyphs[1:]}
        rows = ''.join(f'<{i:0{2*width}X}> <{ord(c):04X}>\n' for c, i in codes.items())

        def encode(text):
            return ''.join(f'{codes[c]:0{width*2}X}' for c in text)

        mapping = doc.make_stream(engine._cmap(width, f'{len(codes)} beginbfchar\n{rows}endbfchar\n'))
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
