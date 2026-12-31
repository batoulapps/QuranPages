import SwiftUI

/// What is needed from a file such as output/050/page.json.
struct QuranPage: Decodable {
    struct Line: Decodable {
        struct Ayah: Decodable {
            struct Word: Decodable { let code: String }
            struct Marker: Decodable { let code: String }
            let words: [Word]
            let marker: Marker?
        }
        let y, height, frame_x, frame_y: Double?
        let font, code: String?
        let ayahs: [Ayah]?

        /// The characters of the line, from right to left.
        var codes: [String] {
            if let code { return [code] }
            return (ayahs ?? []).flatMap { ayah in
                ayah.words.map(\.code) + [ayah.marker?.code].compactMap { $0 }
            }
        }
    }
    let width, height: Double
    let font: String
    let lines: [Line]
}

/// A page that is as large as its space allows. Add its fonts to the app first.
struct QuranPageView: View {
    let page: QuranPage

    var body: some View {
        Canvas { context, size in
            let scale = size.width / page.width
            func draw(_ characters: String, font: String, x: Double, y: Double, color: Color) {
                let text = Text(characters)
                    .font(.custom(font, fixedSize: 20.48 * scale))
                    .foregroundColor(color)
                let point = CGPoint(x: x * scale, y: y * scale)
                context.draw(text, at: point, anchor: .center)
            }
            for line in page.lines {
                // the surah titles of pages 1 and 2 don't have a position
                guard let y = line.y, let height = line.height else { continue }
                let font = line.font ?? page.font
                if let left = line.frame_x, let top = line.frame_y {
                    // the frame around a surah title, in the middle of its box
                    let x = left + 331.89 / 2, y = top + 37.09 / 2
                    draw("\u{e200}", font: font, x: x, y: y, color: .gray)
                }
                // these characters go from left to right, so the last one has to be first
                let characters = line.codes.reversed().joined()
                draw(characters, font: font, x: page.width / 2, y: y + height / 2, color: .primary)
            }
        }
        .aspectRatio(page.width / page.height, contentMode: .fit)
    }
}
