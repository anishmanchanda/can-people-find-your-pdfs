// Asks Apple's PDFKit (Preview, Safari) to search each file for its proof word. swift apple.swift < pairs.tsv
import PDFKit
while let l = readLine() {
    let p = l.components(separatedBy: "\t"); guard p.count == 2, let d = PDFDocument(url: URL(fileURLWithPath: p[0])) else { print("\(l)\t-1"); continue }
    print("\(p[0])\t\(p[1])\t\(d.findString(p[1], withOptions: [.caseInsensitive]).count)")
}
