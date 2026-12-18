"""Foto: file ostili, metadati, adattamento, archivio, rotazione, plugin e riga di comando."""

import contextlib
import io
import random
import unittest
from unittest import mock

from PIL import Image, ImageCms, ImageDraw, PngImagePlugin

from quadretto.core.errors import NothingToShow, PluginError
from quadretto.core.plugin import RenderContext
from quadretto.core.registry import PluginRegistry
from quadretto.plugins.photos import __main__ as cli
from quadretto.plugins.photos import library as library_module
from quadretto.plugins.photos import processing
from quadretto.plugins.photos.errors import PhotoNotFound, PhotoRejected
from quadretto.plugins.photos.library import PhotoLibrary
from quadretto.plugins.photos.rotation import upcoming

from .support import TempDirTestCase, at

SECRET = b"SEGRETO-DA-NON-CONSERVARE"
RED, GREEN, BLUE, WHITE = (220, 0, 0), (0, 200, 0), (0, 0, 220), (255, 255, 255)


def picture(size=(1200, 900), colour=RED, mode="RGB"):
    image = Image.new(mode, size, colour)
    draw = ImageDraw.Draw(image)
    # Una metà diversa, per riconoscere rotazioni e ritagli.
    draw.rectangle((0, 0, size[0] // 2, size[1] - 1), fill=BLUE if mode in ("RGB", "RGBA") else 40)
    return image


def encode(image, kind, **options):
    buffer = io.BytesIO()
    image.save(buffer, format=kind, **options)
    return buffer.getvalue()


def exif_with_secrets(orientation=1):
    exif = Image.Exif()
    exif[0x0112] = orientation
    exif[0x010F] = SECRET.decode()  # marca della fotocamera
    exif.get_ifd(0x8825)[1] = "N"  # blocco GPS
    exif.get_ifd(0x8825)[2] = (45.0, 28.0, 41.0)
    return exif.tobytes()


def profile():
    return ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()


def near(colour, expected, tolerance=30):
    return all(abs(a - b) <= tolerance for a, b in zip(colour, expected))


class StoredFileTest(TempDirTestCase):
    """Di ciò che si riceve resta solo un JPEG 800x480 senza nient'altro."""

    def store(self, source):
        library = PhotoLibrary(self.tmp / "photos", free_bytes=lambda path: 10**12)
        path = library.frame_path(library.add(io.BytesIO(source)))
        data = path.read_bytes()
        with Image.open(path) as image:
            image.load()
            self.assertEqual((image.format, image.size, path.suffix), ("JPEG", (800, 480), ".jpg"))
            self.assertEqual(dict(image.getexif()), {})
            self.assertEqual(set(image.info) - {"jfif", "jfif_version", "jfif_unit", "jfif_density"}, set())
        self.assertNotIn(SECRET, data)
        self.assertEqual(data.count(b"\xff\xd8\xff"), 1)
        path.unlink()

    def test_every_accepted_format(self):
        info = PngImagePlugin.PngInfo()
        info.add_text("Autore", SECRET.decode())
        info.add_itxt("XML:com.adobe.xmp", SECRET.decode())
        xmp = b"<x>" + SECRET + b"</x>"
        sources = {
            "jpeg": encode(
                picture(), "JPEG", exif=exif_with_secrets(), comment=SECRET, icc_profile=profile(), xmp=xmp,
            ) + b"video allegato " + SECRET,
            "jpeg progressivo": encode(picture(), "JPEG", progressive=True, exif=exif_with_secrets()),
            "jpeg di telefono": encode(
                picture(), "MPO", save_all=True, append_images=[picture((600, 450), GREEN)], exif=exif_with_secrets(),
            ),
            "png": encode(picture(), "PNG", pnginfo=info, exif=exif_with_secrets()) + SECRET,
            "webp": encode(picture(), "WEBP", exif=exif_with_secrets(), xmp=xmp, icc_profile=profile()),
        }
        for label, source in sources.items():
            with self.subTest(label):
                self.store(source)


class HostileInputTest(unittest.TestCase):
    def assert_rejected(self, data):
        with self.assertRaises(PhotoRejected):
            processing.process(data)

    def test_wrong_content(self):
        jpeg = encode(picture(), "JPEG")
        for label, data in {
            "vuoto": b"",
            "testo": b"<?php system('id') ?>",
            "gif": encode(picture(), "GIF"),
            "bmp": encode(picture(), "BMP"),
            "jpeg troncato": jpeg[: len(jpeg) // 2],
            "solo intestazione": jpeg[:4],
            "png troncato": encode(picture(), "PNG")[:60],
            "webp troncato": encode(picture(), "WEBP")[:30],
        }.items():
            with self.subTest(label):
                self.assert_rejected(data)

    def test_animations(self):
        for kind in ("PNG", "WEBP"):
            with self.subTest(kind):
                frames = [picture(colour=GREEN)]
                self.assert_rejected(encode(picture(), kind, save_all=True, append_images=frames))

    def test_too_many_pixels(self):
        for kind in ("JPEG", "PNG", "WEBP"):
            with self.subTest(kind), mock.patch.dict(processing.MAX_PIXELS, {kind: 100_000}):
                self.assert_rejected(encode(picture(), kind))
        with mock.patch.object(processing, "MAX_PROGRESSIVE_JPEG_PIXELS", 100_000):
            self.assert_rejected(encode(picture(), "JPEG", progressive=True))
            processing.process(encode(picture(), "JPEG"))  # il JPEG normale ha un limite più alto

    def test_limit_applies_to_decoded_pixels(self):
        with mock.patch.object(processing, "MAX_DECODED_PIXELS", 3_500_000):
            # 12 megapixel normali si decodificano a metà lato (3 megapixel): accettati.
            self.assertEqual(processing.process(encode(picture((4000, 3000)), "JPEG")).size, (800, 480))
            # Un panorama da 4 megapixel non si può ridurre in decodifica: rifiutato.
            self.assert_rejected(encode(picture((8000, 500)), "JPEG"))

    def test_declared_size_far_beyond_the_file(self):
        data = bytearray(encode(picture((64, 64)), "PNG"))
        data[16:24] = (60000).to_bytes(4, "big") * 2
        self.assert_rejected(bytes(data))

    def test_damaged_files_never_raise_anything_else(self):
        rng = random.Random(1)
        small = picture((96, 64))
        sources = [
            encode(small, "JPEG", exif=exif_with_secrets(6)),
            encode(small, "JPEG", progressive=True),
            encode(small, "PNG", exif=exif_with_secrets(6)),
            encode(small, "WEBP", exif=exif_with_secrets(6)),
        ]
        for source in sources:
            for _ in range(300):
                data = bytearray(source)
                for _ in range(rng.randint(1, 6)):
                    data[rng.randrange(len(data))] = rng.randrange(256)
                if rng.random() < 0.3:
                    data = data[: rng.randrange(len(data))]
                try:
                    frame = processing.process(bytes(data))
                except PhotoRejected:
                    continue
                self.assertEqual(frame.size, (800, 480))


class LayoutTest(unittest.TestCase):
    def frame(self, image, kind="PNG", **options):
        return processing.process(encode(image, kind, **options))

    def test_landscape_fills_the_screen(self):
        frame = self.frame(picture((1200, 900)))
        self.assertEqual(frame.size, (800, 480))
        self.assertTrue(near(frame.getpixel((5, 5)), BLUE))
        self.assertTrue(near(frame.getpixel((794, 474)), RED))

    def test_portrait_is_whole_with_blurred_sides(self):
        source = Image.new("RGB", (600, 900), WHITE)
        ImageDraw.Draw(source).rectangle((0, 0, 599, 40), fill=GREEN)
        ImageDraw.Draw(source).rectangle((0, 859, 599, 899), fill=RED)
        frame = self.frame(source)
        self.assertTrue(near(frame.getpixel((400, 5)), GREEN), "il bordo superiore non va tagliato")
        self.assertTrue(near(frame.getpixel((400, 474)), RED), "il bordo inferiore non va tagliato")
        self.assertFalse(near(frame.getpixel((20, 5)), (0, 0, 0)), "ai lati c'è lo sfondo, non nero")

    def test_rotated_photo_is_straightened(self):
        # 6 = ruotare di 90° in senso orario: la metà sinistra (blu) finisce in alto e la foto diventa verticale.
        for kind in ("JPEG", "PNG", "WEBP"):
            with self.subTest(kind):
                frame = self.frame(picture((900, 600)), kind, exif=exif_with_secrets(orientation=6))
                self.assertTrue(near(frame.getpixel((400, 30)), BLUE, 60))
                self.assertTrue(near(frame.getpixel((400, 450)), RED, 60))

    def test_large_photo(self):
        self.assertEqual(self.frame(picture((4080, 3072)), "JPEG").size, (800, 480))

    def test_other_colour_modes(self):
        transparent = Image.new("RGBA", (900, 600), (0, 0, 0, 0))
        palette = picture((900, 600)).convert("P")
        for label, image, kind, expected in (
            ("trasparente su bianco", transparent, "PNG", WHITE),
            ("grigio 16 bit", Image.new("I;16", (900, 600), 32768), "PNG", (128, 128, 128)),
            ("a tavolozza", palette, "PNG", BLUE),
            ("grigio", Image.new("L", (900, 600), 90), "JPEG", (90, 90, 90)),
            ("cmyk", Image.new("CMYK", (900, 600), (0, 0, 0, 0)), "JPEG", WHITE),
        ):
            with self.subTest(label):
                self.assertTrue(near(self.frame(image, kind).getpixel((5, 5)), expected))


class LibraryTest(TempDirTestCase):
    def setUp(self):
        super().setUp()
        self.library = PhotoLibrary(self.tmp / "photos", free_bytes=lambda path: 10**12)

    def add(self, **options):
        return self.library.add(io.BytesIO(encode(picture(), "JPEG", **options)))

    def files(self):
        return sorted(p.name for p in (self.tmp / "photos").rglob("*") if p.is_file())

    def test_add_list_remove(self):
        first, second = self.add(exif=exif_with_secrets()), self.add()
        self.assertEqual(self.library.ids(), [first, second])
        self.assertEqual(self.library.load_frame(first).size, (800, 480))
        self.assertEqual(self.files(), sorted([f"{first}.jpg", f"{second}.jpg"]))
        self.library.remove(first)
        self.assertEqual(self.library.ids(), [second])
        self.assertEqual(self.files(), [f"{second}.jpg"])

    def test_identifiers_cannot_reach_other_files(self):
        (self.tmp / "segreto.jpg").write_bytes(b"x")
        for bad in ("../segreto", "..\\segreto", "/etc/passwd", "", "00000000000000000000-0000000g"):
            with self.subTest(bad), self.assertRaises(PhotoNotFound):
                self.library.remove(bad)
        self.assertTrue((self.tmp / "segreto.jpg").exists())

    def test_too_big_is_rejected(self):
        with mock.patch.object(library_module, "MAX_FILE_BYTES", 1000), self.assertRaises(PhotoRejected):
            self.add()
        self.assertEqual(self.files(), [])

    def test_full_card_is_rejected(self):
        library = PhotoLibrary(self.tmp / "photos", free_bytes=lambda path: library_module.MIN_FREE_BYTES - 1)
        with self.assertRaises(PhotoRejected):
            library.add(io.BytesIO(encode(picture(), "JPEG")))
        self.assertEqual(self.files(), [])

    def test_nothing_is_left_when_writing_fails(self):
        data = io.BytesIO(encode(picture(), "JPEG"))  # prima di guastare il salvataggio
        with mock.patch.object(Image.Image, "save", side_effect=OSError("disco")):
            with self.assertRaises(OSError):
                self.library.add(data)
        self.assertEqual(self.files(), [])


class RotationTest(unittest.TestCase):
    IDS = [f"{n:020d}-aaaaaaaa" for n in range(7)]

    def play(self, order, turns, ids=None, memory=None, seed=3):
        rng, memory, shown = random.Random(seed), memory or {}, []
        for _ in range(turns):
            photo_id, memory = next(upcoming(ids or self.IDS, order, memory, rng))
            shown.append(photo_id)
        return shown

    def test_sequential_follows_upload_order_and_wraps(self):
        self.assertEqual(self.play("sequential", 9), self.IDS + self.IDS[:2])

    def test_sequential_survives_a_deleted_photo(self):
        shown = self.play("sequential", 1, ids=self.IDS[3:], memory={"last": self.IDS[2]})
        self.assertEqual(shown, [self.IDS[3]])

    def test_random_shows_every_photo_before_repeating(self):
        shown = self.play("random", 7)
        self.assertEqual(sorted(shown), self.IDS)
        self.assertNotEqual(shown, self.IDS)

    def test_random_never_shows_the_same_photo_twice_in_a_row(self):
        for count in (2, 3, 7):
            for seed in range(40):
                shown = self.play("random", 30, ids=self.IDS[:count], seed=seed)
                self.assertTrue(all(a != b for a, b in zip(shown, shown[1:])), (count, seed, shown))
                self.assertEqual(set(shown), set(self.IDS[:count]))

    def test_single_photo_and_garbage_memory(self):
        for order in ("random", "sequential"):
            shown = self.play(order, 3, ids=self.IDS[:1], memory={"last": 7, "seed": [], "after": None})
            self.assertEqual(shown, self.IDS[:1] * 3)


class PluginTest(TempDirTestCase):
    def render(self, state, order="sequential"):
        context = RenderContext((800, 480), at(10), self.tmp, state, random.Random(1))
        return PluginRegistry().create("photos").render(context, {"order": order})

    def test_manifest_is_accepted(self):
        info = PluginRegistry().info("photos")
        self.assertTrue(info.photographic)
        self.assertEqual([field.key for field in info.fields], ["order"])

    def test_empty_library(self):
        with self.assertRaises(NothingToShow):
            self.render({})

    def test_requested_photo_is_shown_without_moving_the_rotation(self):
        library = PhotoLibrary(self.tmp, free_bytes=lambda path: 10**12)
        red = library.add(io.BytesIO(encode(Image.new("RGB", (800, 480), (220, 30, 30)), "JPEG")))
        library.add(io.BytesIO(encode(Image.new("RGB", (800, 480), (30, 30, 220)), "JPEG")))
        state = {"last": red}
        plugin = PluginRegistry().create("photos")
        context = RenderContext((800, 480), at(10), self.tmp, state, random.Random(1), requested=red)
        image = plugin.render(context, {"order": "sequential"})
        self.assertGreater(image.convert("RGB").getpixel((400, 240))[0], 150)
        self.assertEqual(state, {"last": red})

    def test_unknown_or_damaged_request_falls_back_to_the_rotation(self):
        library = PhotoLibrary(self.tmp, free_bytes=lambda path: 10**12)
        first = library.add(io.BytesIO(encode(picture(), "JPEG")))
        second = library.add(io.BytesIO(encode(picture(), "JPEG")))
        plugin = PluginRegistry().create("photos")
        for requested in ("20261211000000000000-0000000a", second):
            with self.subTest(requested):
                if requested == second:
                    library.frame_path(second).write_bytes(b"guasto")
                state = {}
                context = RenderContext((800, 480), at(10), self.tmp, state, random.Random(1), requested=requested)
                self.assertEqual(plugin.render(context, {"order": "sequential"}).size, (800, 480))
                self.assertEqual(state, {"last": first})

    def test_damaged_frame_is_skipped(self):
        library = PhotoLibrary(self.tmp, free_bytes=lambda path: 10**12)
        first = library.add(io.BytesIO(encode(picture(), "JPEG")))
        second = library.add(io.BytesIO(encode(picture(), "JPEG")))
        library.frame_path(first).write_bytes(b"guasto")
        state = {}
        self.assertEqual(self.render(state).size, (800, 480))
        self.assertEqual(state, {"last": second})
        library.frame_path(second).write_bytes(b"guasto")
        with self.assertRaises(PluginError):
            self.render(state)


class CommandLineTest(TempDirTestCase):
    def run_cli(self, *arguments):
        output = io.StringIO()
        with contextlib.redirect_stdout(output), mock.patch.object(library_module, "MIN_FREE_BYTES", 0):
            code = cli.main(["--data-dir", str(self.tmp), *arguments])
        return code, output.getvalue().split("\n")

    def test_add_list_remove(self):
        good, bad = self.tmp / "bene.jpg", self.tmp / "male.jpg"
        good.write_bytes(encode(picture(), "JPEG"))
        bad.write_bytes(b"non sono una foto")
        with self.assertLogs("quadretto.photos", "ERROR") as logs:
            code, lines = self.run_cli("add", str(good), str(bad), str(self.tmp / "assente.jpg"))
        self.assertEqual(code, 1)
        self.assertEqual(len(logs.output), 2)
        photo_id = lines[0].split()[0]
        self.assertEqual(self.run_cli("list"), (0, [photo_id, ""]))
        self.assertEqual(self.run_cli("remove", photo_id)[0], 0)
        self.assertEqual(self.run_cli("list"), (0, [""]))


if __name__ == "__main__":
    unittest.main()
