//! Recognising a picture file by its first bytes.
//!
//! A file brought by a user is named and labelled by whoever sent it, and neither can be
//! trusted: the control plane decides what a file is from its content, and names it itself.

/// The picture formats a user may bring.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum PictureFormat {
    Png,
    Jpeg,
    Webp,
}

impl PictureFormat {
    /// IANA media type.
    pub fn media_type(self) -> &'static str {
        match self {
            Self::Png => "image/png",
            Self::Jpeg => "image/jpeg",
            Self::Webp => "image/webp",
        }
    }

    /// Extension of the file the picture is stored in, without the dot.
    pub fn extension(self) -> &'static str {
        match self {
            Self::Png => "png",
            Self::Jpeg => "jpg",
            Self::Webp => "webp",
        }
    }
}

/// The format a file starts like, or `None` when it is none of the accepted ones.
///
/// Only the signature is read. A file that starts well and is damaged further on is found out
/// by the worker that decodes it; what matters here is never to store, under a picture's name,
/// something a browser would open as a page (SVG and HTML have no place in this list).
pub fn recognise(bytes: &[u8]) -> Option<PictureFormat> {
    const PNG: &[u8] = b"\x89PNG\r\n\x1a\n";
    const JPEG: &[u8] = b"\xff\xd8\xff";
    if bytes.starts_with(PNG) {
        Some(PictureFormat::Png)
    } else if bytes.starts_with(JPEG) {
        Some(PictureFormat::Jpeg)
    } else if bytes.len() >= 12 && &bytes[..4] == b"RIFF" && &bytes[8..12] == b"WEBP" {
        Some(PictureFormat::Webp)
    } else {
        None
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_three_formats_are_recognised_by_their_signature() {
        assert_eq!(recognise(b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR"), Some(PictureFormat::Png));
        assert_eq!(recognise(b"\xff\xd8\xff\xe0\0\x10JFIF"), Some(PictureFormat::Jpeg));
        assert_eq!(recognise(b"RIFF\x24\0\0\0WEBPVP8 "), Some(PictureFormat::Webp));
    }

    #[test]
    fn anything_else_is_refused() {
        assert_eq!(recognise(b""), None);
        assert_eq!(recognise(b"<svg xmlns=\"http://www.w3.org/2000/svg\"/>"), None);
        assert_eq!(recognise(b"<!doctype html><script>"), None);
        assert_eq!(recognise(b"GIF89a"), None);
        // A RIFF file that is not WebP (a WAV sound), and a WebP cut before its name.
        assert_eq!(recognise(b"RIFF\x24\0\0\0WAVEfmt "), None);
        assert_eq!(recognise(b"RIFF\x24\0\0\0WEB"), None);
    }

    #[test]
    fn each_format_has_its_media_type_and_extension() {
        assert_eq!(PictureFormat::Png.media_type(), "image/png");
        assert_eq!(PictureFormat::Jpeg.extension(), "jpg");
        assert_eq!(PictureFormat::Webp.media_type(), "image/webp");
    }
}
