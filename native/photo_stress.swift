import Foundation
import CoreImage
import AppKit

var shouldStop = false
signal(SIGTERM) { _ in shouldStop = true }
signal(SIGINT) { _ in shouldStop = true }

let width = 4800
let height = 3200
let colorSpace = CGColorSpaceCreateDeviceRGB()
let context = CIContext(options: [.useSoftwareRenderer: false])

// Create synthetic high-res photo buffer
var pixels = [UInt8](repeating: 0, count: width * height * 4)
for i in stride(from: 0, to: pixels.count, by: 4) {
    pixels[i] = UInt8((i / 4) % 255)
    pixels[i + 1] = UInt8(((i / 4) * 3) % 255)
    pixels[i + 2] = UInt8(((i / 4) * 7) % 255)
    pixels[i + 3] = 255
}

let data = Data(pixels)
let baseImage = CIImage(bitmapData: data,
                        bytesPerRow: width * 4,
                        size: CGSize(width: width, height: height),
                        format: .RGBA8,
                        colorSpace: colorSpace)

while !shouldStop {
    autoreleasepool {
        var img = baseImage
        if let blur = CIFilter(name: "CIGaussianBlur") {
            blur.setValue(img, forKey: kCIInputImageKey)
            blur.setValue(4.0, forKey: kCIInputRadiusKey)
            if let out = blur.outputImage { img = out }
        }
        if let sharpen = CIFilter(name: "CIUnsharpMask") {
            sharpen.setValue(img, forKey: kCIInputImageKey)
            sharpen.setValue(2.5, forKey: kCIInputRadiusKey)
            sharpen.setValue(1.2, forKey: kCIInputIntensityKey)
            if let out = sharpen.outputImage { img = out }
        }
        if let color = CIFilter(name: "CIColorControls") {
            color.setValue(img, forKey: kCIInputImageKey)
            color.setValue(1.15, forKey: kCIInputSaturationKey)
            color.setValue(1.08, forKey: kCIInputContrastKey)
            if let out = color.outputImage { img = out }
        }
        let rect = CGRect(x: 0, y: 0, width: width, height: height)
        if let cgImg = context.createCGImage(img, from: rect) {
            let rep = NSBitmapImageRep(cgImage: cgImg)
            _ = rep.representation(using: .jpeg, properties: [.compressionFactor: 0.92])
        }
    }
}
