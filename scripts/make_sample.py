"""Build the invented notice with a locally supplied open-licensed Hindi TTF.

Run from the repository with ../.venv/bin/python scripts/make_sample.py FONT.ttf.
CoreText provides the shaped glyph positions and fontTools builds the demo font.
"""
import argparse
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from fontTools.fontBuilder import FontBuilder
from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.pens.transformPen import TransformPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont
import pikepdf as pdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from zero_results.legacy import to_unicode
from zero_results.pdf import _cmap

# Fictional notice: Office notice / The town library / will be closed on Monday.
NOTICE = ('dk;kZy; lwpuk', 'uxj iqLrdky;', 'lkseokj can jgsxkA')
NAME = 'KrutiDev010'  # Name used by the synthetic test fixture.
SHAPER = """
import CoreText
import Foundation

let args = CommandLine.arguments
let url = URL(fileURLWithPath: args[1])
var error: Unmanaged<CFError>?
if !CTFontManagerRegisterFontsForURL(url as CFURL, .process, &error) {
    fatalError("Could not register the local font")
}
let descriptor = (CTFontManagerCreateFontDescriptorsFromURL(url as CFURL) as! [CTFontDescriptor])[0]
let font = CTFontCreateWithFontDescriptor(descriptor, 1000, nil)
let key = NSAttributedString.Key(kCTFontAttributeName as String)
let words = args.dropFirst(2).map { word -> [String: Any] in
    let line = CTLineCreateWithAttributedString(NSAttributedString(string: word, attributes: [key: font]))
    var glyphs: [[Double]] = []
    for run in CTLineGetGlyphRuns(line) as! [CTRun] {
        let attributes = CTRunGetAttributes(run) as NSDictionary
        let runFont = attributes[kCTFontAttributeName] as! CTFont
        precondition(CTFontCopyPostScriptName(runFont) == CTFontCopyPostScriptName(font), "Font fallback")
        let count = CTRunGetGlyphCount(run)
        var ids = [CGGlyph](repeating: 0, count: count)
        var positions = [CGPoint](repeating: .zero, count: count)
        CTRunGetGlyphs(run, CFRangeMake(0, count), &ids)
        CTRunGetPositions(run, CFRangeMake(0, count), &positions)
        for (id, pos) in zip(ids, positions) {
            precondition(id != 0, "Missing glyph")
            glyphs.append([Double(id), pos.x, pos.y])
        }
    }
    return ["glyphs": glyphs, "width": CTLineGetTypographicBounds(line, nil, nil, nil)]
}
FileHandle.standardOutput.write(try JSONSerialization.data(withJSONObject: words))
"""


def shape(path, words):
    with TemporaryDirectory() as folder:
        script = Path(folder) / 'shape.swift'
        script.write_text(SHAPER)
        return json.loads(subprocess.check_output([
            'swift', '-module-cache-path', folder, str(script), str(path.resolve()), *words,
        ]))


def build_font(source, path, words):
    glyph_set = source.getGlyphSet()
    scale = 1000 / source['head'].unitsPerEm
    glyphs = {'.notdef': TTGlyphPen(None).glyph()}
    metrics = {'.notdef': (500, 0)}
    mapping = {}
    snippets = {}
    shaped = shape(path, [to_unicode(word)[0] for word in words])
    for word, outline in zip(words, shaped, strict=True):
        width = round(outline['width'] / len(word))
        codes = []
        for index, char in enumerate(word):
            cid = len(glyphs)
            name = f'demo{cid}'
            pen = TTGlyphPen(None)
            if index == 0:
                for gid, x, y in outline['glyphs']:
                    recording = DecomposingRecordingPen(glyph_set)
                    glyph_set[source.getGlyphName(int(gid))].draw(recording)
                    recording.replay(TransformPen(pen, (scale, 0, 0, scale, x, y)))
            glyphs[name] = pen.glyph()
            glyphs[name].recalcBounds(glyphs)
            metrics[name] = (width, getattr(glyphs[name], 'xMin', 0))
            mapping[cid] = char
            codes.append(f'{cid:04X}')
        snippets[word] = (''.join(codes), width * len(word))

    builder = FontBuilder(1000, isTTF=True)
    builder.setupGlyphOrder(list(glyphs))
    builder.setupCharacterMap({0xE000 + i: name for i, name in enumerate(glyphs) if i})
    builder.setupGlyf(glyphs)
    builder.setupHorizontalMetrics(metrics)
    builder.setupHorizontalHeader(ascent=1000, descent=-300)
    names = {'familyName': NAME, 'styleName': 'Regular', 'psName': NAME}
    for key, name_id in (('copyright', 0), ('licenseDescription', 13), ('licenseInfoURL', 14)):
        if value := source['name'].getDebugName(name_id):
            names[key] = value
    builder.setupNameTable(names)
    builder.setupOS2()
    builder.setupPost(keepGlyphNames=False)
    output = BytesIO()
    builder.save(output)
    return output.getvalue(), [entry[0] for name, entry in metrics.items() if name != '.notdef'], mapping, snippets


def make_pdf(source, path, destination):
    words = list(dict.fromkeys(' '.join(NOTICE).split()))
    program, widths, mapping, snippets = build_font(source, path, words)
    with pdf.new() as document:
        name = pdf.Name('/' + NAME)
        descriptor = pdf.Dictionary(
            Type=pdf.Name.FontDescriptor, FontName=name, Flags=32,
            FontBBox=[-300, -300, 6000, 1000], ItalicAngle=0,
            Ascent=1000, Descent=-300, CapHeight=700, StemV=80,
            FontFile2=document.make_stream(program),
        )
        descendant = pdf.Dictionary(
            Type=pdf.Name.Font, Subtype=pdf.Name.CIDFontType2, BaseFont=name,
            FontDescriptor=descriptor, CIDToGIDMap=pdf.Name.Identity,
            W=[1, widths], CIDSystemInfo=pdf.Dictionary(
                Registry='Adobe', Ordering='Identity', Supplement=0),
        )
        rows = ''.join(f'<{cid:04X}> <{ord(char):04X}>\n' for cid, char in mapping.items())
        font = pdf.Dictionary(
            Type=pdf.Name.Font, Subtype=pdf.Name.Type0, BaseFont=name,
            Encoding=pdf.Name('/Identity-H'), DescendantFonts=[descendant],
            ToUnicode=document.make_stream(_cmap(2, f'{len(mapping)} beginbfchar\n{rows}endbfchar\n')),
        )
        page = document.add_blank_page(page_size=(450, 230))
        page.Resources = pdf.Dictionary(Font=pdf.Dictionary(Hin=document.make_indirect(font)))
        operators = ['0.1 0.18 0.16 rg', '36 183 56 3 re f']
        for line, y, size in zip(NOTICE, (140, 94, 59), (30, 23, 23), strict=True):
            x = 36
            for word in line.split():
                encoded, width = snippets[word]
                operators.append(f'BT /Hin {size} Tf {x:.3f} {y} Td <{encoded}> Tj ET')
                x += width * size / 1000 + size * .3
        page.Contents = document.make_stream('\n'.join(operators).encode('ascii'))
        document.docinfo['/Title'] = 'Zero Results — Fictional office notice'
        document.save(destination)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('font', type=Path, help='Local Devanagari TrueType font under the SIL Open Font License')
    args = parser.parse_args()
    with TTFont(args.font) as source:
        names = source['name']
        license_info = ' '.join(names.getDebugName(i) or '' for i in (13, 14)).lower()
        if ('open font license' not in license_info and 'openfontlicense.org' not in license_info
                and 'scripts.sil.org/ofl' not in license_info):
            parser.error('The font does not identify itself as SIL Open Font License.')
        if 'glyf' not in source or 'fvar' in source:
            parser.error('Choose a static TrueType font with glyf outlines.')
        letters = {ord(char) for line in NOTICE for word in line.split()
                   for char in to_unicode(word)[0]}
        if not letters <= source.getBestCmap().keys():
            parser.error('The font does not cover the Hindi characters required by the notice.')
        make_pdf(source, args.font, ROOT / 'zero_results/static/sample.pdf')


if __name__ == '__main__':
    main()
