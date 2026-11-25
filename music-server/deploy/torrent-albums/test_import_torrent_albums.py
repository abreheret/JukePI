"""Tests for import-torrent-albums.py:  python3 -m unittest discover -s music-server/deploy/torrent-albums
The end-to-end tests need ffmpeg/ffprobe (skipped without). Online covers are tested against a fake Deezer
server on 127.0.0.1: nothing is sent to the internet."""

import http.server
import importlib.util
import json
import os
import shutil
import subprocess
import tempfile
import threading
import unittest
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))


def load(env):
    """Loads the script as a module with these environment variables (it reads them at import)."""
    old = {k: os.environ.get(k) for k in env}
    os.environ.update(env)
    try:
        spec = importlib.util.spec_from_file_location("import_torrent_albums", os.path.join(HERE, "import-torrent-albums.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    finally:
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


M = load({})


def touch(path, data=b"x"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)


JPEG = b"\xff\xd8\xff\xe0" + bytes(4000)


class FakeDeezer:
    """Answers /search/album with `albums` [(title, artist)] whatever the query, and /cover<i>.jpg with `image`."""

    def __init__(self, albums, image=JPEG):
        self.albums, self.image, self.queries = albums, image, []
        fake = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                url = urllib.parse.urlsplit(self.path)
                if url.path == "/search/album":
                    fake.queries.append(urllib.parse.parse_qs(url.query)["q"][0])
                    data = [{"title": t, "artist": {"name": a}, "cover_xl": f"{fake.base}/cover{i}.jpg"}
                            for i, (t, a) in enumerate(fake.albums)]
                    body, kind = json.dumps({"data": data}).encode(), "application/json"
                else:
                    body, kind = fake.image, "image/jpeg"
                self.send_response(200)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.search = self.base + "/search/album"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


class OnlineCover(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.deezer = FakeDeezer([("Le Chant des sirènes (Deluxe)", "Orelsan"), ("Le Chant des sirènes", "Orelsan")])
        self.m = load({"DEEZER_SEARCH_URL": self.deezer.search})

    def tearDown(self):
        self.deezer.close()
        shutil.rmtree(self.dir)

    def test_norm(self):
        self.assertEqual(M.norm("Le Chant des Sirènes (Deluxe)"), "lechantdessirenes")
        self.assertEqual(M.norm("AC/DC"), M.norm("AC_DC"))  # folder names are NTFS-safe
        self.assertEqual(M.norm("[Live]"), "")
        self.assertEqual(M.norm("1997 - Bästard"), "bastard")
        self.assertEqual(M.norm("1999"), "1999")

    def test_exact_match_only(self):
        url = self.m.deezer_cover_url("ORELSAN", "Le Chant Des Sirènes")
        self.assertEqual(url, self.deezer.base + "/cover0.jpg")  # brackets ignored: first one wins
        self.assertEqual(self.deezer.queries[0], 'artist:"ORELSAN" album:"Le Chant Des Sirènes"')
        self.assertIsNone(self.m.deezer_cover_url("Orelsan", "Civilisation"))
        self.assertIsNone(self.m.deezer_cover_url("Someone Else", "Le Chant Des Sirènes"))

    def test_saves_cover(self):
        track = os.path.join(self.dir, "01.mp3")
        touch(track)
        self.assertTrue(self.m.add_online_cover(self.dir, "Orelsan", "Le Chant Des Sirènes", [track]))
        with open(os.path.join(self.dir, "cover.jpg"), "rb") as f:
            self.assertEqual(f.read(), JPEG)

    def test_no_request_for_compilations(self):
        track = os.path.join(self.dir, "01.mp3")
        touch(track)
        self.assertFalse(self.m.add_online_cover(self.dir, "Various Artists", "Le Chant Des Sirènes", [track]))
        self.assertEqual(self.deezer.queries, [])

    def test_not_an_image(self):
        self.deezer.image = b"<html>error</html>" * 100
        track = os.path.join(self.dir, "01.mp3")
        touch(track)
        self.assertFalse(self.m.add_online_cover(self.dir, "Orelsan", "Le Chant Des Sirènes", [track]))
        self.assertFalse(os.path.exists(os.path.join(self.dir, "cover.jpg")))

    def test_server_down(self):
        self.deezer.close()
        self.deezer = FakeDeezer([])  # closed again in tearDown
        self.m.DEEZER_SEARCH = "http://127.0.0.1:9/search/album"
        track = os.path.join(self.dir, "01.mp3")
        touch(track)
        self.assertFalse(self.m.add_online_cover(self.dir, "Orelsan", "Le Chant Des Sirènes", [track]))


class Names(unittest.TestCase):
    def test_split_folder_name(self):
        s = M.split_folder_name
        self.assertEqual(s("Oasis - Definitely Maybe (1994) [MP3 320]"), ("Oasis", "Definitely Maybe"))
        self.assertEqual(s("Daft Punk - 2001 - Discovery"), ("Daft Punk", "Discovery"))
        self.assertEqual(s("Björk - Homogenic [WEB] (Remastered)"), ("Björk", "Homogenic"))
        self.assertEqual(s("Some Album"), (None, "Some Album"))
        self.assertEqual(s("Air - Moon Safari - 1998"), ("Air", "Moon Safari"))

    def test_clean_name(self):
        c = M.clean_name
        self.assertEqual(c('AC/DC: "Live"?', "x"), "AC_DC_ _Live__")
        self.assertEqual(c("  Album...  ", "x"), "Album")
        self.assertEqual(c("", "Unknown"), "Unknown")
        self.assertEqual(len(c("a" * 300, "x")), 120)


class Planning(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.tags = {}

    def tearDown(self):
        shutil.rmtree(self.dir)

    def mp3(self, rel, album="", artist="", album_artist=""):
        p = os.path.join(self.dir, rel)
        touch(p)
        self.tags[p] = {"album": album, "artist": artist, "album_artist": album_artist}
        return p

    def plan(self, rel):
        return sorted(
            (a, b, os.path.relpath(base, self.dir), len(files), img)
            for a, b, base, files, img in M.plan_albums(os.path.join(self.dir, rel), self.tags.get)
        )

    def test_tagged_album(self):
        self.mp3("T/01.mp3", "Definitely Maybe", "Oasis")
        self.mp3("T/02.mp3", "Definitely Maybe", "Oasis")
        self.assertEqual(self.plan("T"), [("Oasis", "Definitely Maybe", "T", 2, True)])

    def test_multi_disc_keeps_cd_folders(self):
        self.mp3("T/CD1/01.mp3", "Double", "Artist")
        self.mp3("T/CD2/01.mp3", "Double", "Artist")
        self.assertEqual(self.plan("T"), [("Artist", "Double", "T", 2, True)])

    def test_compilation_and_feat(self):
        self.mp3("C/01.mp3", "Hits", "A")
        self.mp3("C/02.mp3", "Hits", "B")
        self.mp3("C/03.mp3", "Hits", "C")
        self.assertEqual(self.plan("C")[0][:2], ("Various Artists", "Hits"))
        self.mp3("D/01.mp3", "Duo", "A")
        self.mp3("D/02.mp3", "Duo", "B")
        self.assertEqual(self.plan("D")[0][:2], ("Various Artists", "Duo"))  # 1 of 2 is not a majority
        self.mp3("F/01.mp3", "Album", "Drake")
        self.mp3("F/02.mp3", "Album", "Drake feat. Rihanna")
        self.mp3("F/03.mp3", "Album", "Other")
        self.assertEqual(self.plan("F")[0][:2], ("Drake", "Album"))
        self.mp3("G/01.mp3", "Album", "A", album_artist="The Band")
        self.mp3("G/02.mp3", "Album", "B", album_artist="The Band")
        self.assertEqual(self.plan("G")[0][:2], ("The Band", "Album"))

    def test_untagged_discography(self):
        self.mp3("Radiohead - Discography/1997 - OK Computer/01.mp3")
        self.mp3("Radiohead - Discography/2000 - Kid A/01.mp3")
        self.mp3("Radiohead - Discography/2000 - Kid A/02.mp3")
        self.assertEqual(
            self.plan("Radiohead - Discography"),
            [
                ("Radiohead", "Kid A", "Radiohead - Discography/2000 - Kid A", 2, True),
                ("Radiohead", "OK Computer", "Radiohead - Discography/1997 - OK Computer", 1, True),
            ],
        )

    def test_untagged_cd_folders_are_one_album(self):
        self.mp3("Air - Moon Safari (1998)/CD1/01.mp3")
        self.mp3("Air - Moon Safari (1998)/CD2/01.mp3")
        self.assertEqual(self.plan("Air - Moon Safari (1998)"), [("Air", "Moon Safari", "Air - Moon Safari (1998)", 2, True)])

    def test_flac_and_mp3_of_one_album_keeps_the_mp3(self):
        self.mp3("T/mp3/01.mp3", "Album", "Artist")
        self.mp3("T/flac/01.flac", "Album", "Artist")
        self.mp3("U/01.flac", "Lossless", "Artist")
        self.assertEqual(self.plan("T"), [("Artist", "Album", "T/mp3", 1, True)])
        self.assertEqual(self.plan("U"), [("Artist", "Lossless", "U", 1, True)])

    def test_unreadable_file_blocks_the_torrent(self):
        self.mp3("T/01.flac", "Album", "Artist")
        p = self.mp3("T/02.flac", "", "")
        self.tags[p]["readable"] = False
        with self.assertRaises(M.Unreadable):
            self.plan("T")

    def test_single_file(self):
        self.mp3("Artist - Song.mp3")
        self.assertEqual(self.plan("Artist - Song.mp3"), [("Artist", "Singles", ".", 1, False)])
        self.mp3("x.mp3", "Real Album", "Someone")
        self.assertEqual(self.plan("x.mp3"), [("Someone", "Real Album", ".", 1, False)])


class Library(unittest.TestCase):
    """Temporary downloads folder and library, with helpers (no test of its own)."""

    def setUp(self):
        self.root = tempfile.mkdtemp()
        j = lambda *p: os.path.join(self.root, *p)
        self.downloads, self.music = j("downloads"), j("music")
        os.makedirs(self.downloads)
        os.makedirs(self.music)
        self.finished, self.done = j("finished.txt"), j("state", "done.txt")
        self.m = load({
            "DOWNLOADS": self.downloads, "CONTAINER_DOWNLOADS": "/downloads", "FINISHED_LIST": self.finished,
            "DONE_LIST": self.done, "MUSIC_ROOT": self.music, "STAGING": j("incoming"),
            "SCAN_URL": "http://127.0.0.1:9/scan", "REQUIRE_MOUNTED": "0",
        })

    def tearDown(self):
        shutil.rmtree(self.root)

    def make_mp3(self, rel, **tags):
        p = os.path.join(self.downloads, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        meta = [a for k, v in tags.items() for a in ("-metadata", f"{k}={v}")]
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=d=0.2", *meta, p], check=True)

    def finish(self, name):
        with open(self.finished, "a") as f:
            f.write(f"/downloads/{name}\n")

    def files(self):
        return sorted(os.path.relpath(os.path.join(d, f), self.music) for d, _, fs in os.walk(self.music) for f in fs)


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "ffmpeg not installed")
class EndToEnd(Library):
    def test_import(self):
        t = "Oasis - Definitely Maybe (1994) [MP3]"
        self.make_mp3(f"{t}/CD1/01 - Rock.mp3", artist="Oasis", album="Definitely Maybe")
        self.make_mp3(f"{t}/CD2/01 - Live.mp3", artist="Oasis", album="Definitely Maybe")
        touch(os.path.join(self.downloads, t, "cover.jpg"))
        touch(os.path.join(self.downloads, t, "release.nfo"))
        self.finish(t)
        self.finish("Not Music")  # no MP3: just marked as done
        touch(os.path.join(self.downloads, "Not Music", "movie.mkv"))
        self.m.main()
        self.assertEqual(self.files(), [
            "Oasis/Definitely Maybe/CD1/01 - Rock.mp3",
            "Oasis/Definitely Maybe/CD2/01 - Live.mp3",
            "Oasis/Definitely Maybe/cover.jpg",
        ])
        with open(self.done) as f:
            self.assertEqual(f.read().splitlines(), [f"/downloads/{t}", "/downloads/Not Music"])
        self.assertFalse(os.path.exists(os.path.join(self.root, "incoming")))

        # FLAC: converted to MP3 320k, tags and embedded cover kept, hi-res resampled to 48 kHz
        f = "Björk - Homogenic (1997) [FLAC 24-96]"
        cover = os.path.join(self.root, "c.png")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=red:s=64x64:d=1", "-frames:v", "1", cover], check=True)
        p = os.path.join(self.downloads, f, "01 - Hunter.flac")
        os.makedirs(os.path.dirname(p))
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=d=1:sample_rate=96000", "-i", cover,
                        "-map", "0", "-map", "1", "-c:v", "png", "-disposition:v", "attached_pic",
                        "-metadata", "artist=Björk", "-metadata", "album=Homogenic", "-metadata", "title=Hunter",
                        "-metadata", "track=1", p], check=True)
        self.make_mp3(f"{f}/02 - Joga.flac", artist="Björk", album="Homogenic", title="Joga")  # no cover
        self.finish(f)
        self.m.main()
        out = os.path.join(self.music, "Björk", "Homogenic")
        self.assertEqual(sorted(os.listdir(out)), ["01 - Hunter.mp3", "02 - Joga.mp3"])
        probe = lambda q: subprocess.run(["ffprobe", "-v", "error", *q, os.path.join(out, "01 - Hunter.mp3")],
                                         capture_output=True, text=True).stdout.strip()
        self.assertEqual(sorted(probe(["-show_entries", "format_tags=artist,album,title,track", "-of", "default=nw=1"]).split("\n")),
                         ["TAG:album=Homogenic", "TAG:artist=Björk", "TAG:title=Hunter", "TAG:track=1"])
        self.assertEqual(probe(["-select_streams", "a:0", "-show_entries", "stream=codec_name,sample_rate,bit_rate", "-of", "csv=p=0"]),
                         "mp3,48000,320000")
        self.assertEqual(probe(["-select_streams", "v", "-show_entries", "stream=codec_name", "-of", "csv=p=0"]), "png")
        shutil.rmtree(os.path.join(self.music, "Björk"))

        # the downloads disk drops in the middle of a conversion: nothing imported, retried at the next run
        g = "Vanishing - Album"
        for i in range(4):
            self.make_mp3(f"{g}/0{i} - T.flac", artist="Vanishing", album="Album")
        self.finish(g)
        real = self.m.to_mp3
        def flaky(src, target):
            shutil.rmtree(os.path.join(self.downloads, g), ignore_errors=True)  # the disk "drops"
            return real(src, target)
        self.m.to_mp3 = flaky
        self.m.main()
        self.m.to_mp3 = real
        self.assertFalse(os.path.exists(os.path.join(self.music, "Vanishing")))
        with open(self.done) as f:
            self.assertNotIn(f"/downloads/{g}", f.read().splitlines())

        # a file with missing data (zeros: the disk dropped while writing it): nothing imported, retried
        h = "Holes - Album"
        self.make_mp3(f"{h}/01 - ok.flac", artist="Holes", album="Album")
        touch(os.path.join(self.downloads, h, "02 - zeros.flac"), bytes(4096))
        self.finish(h)
        self.m.main()
        self.assertFalse(os.path.exists(os.path.join(self.music, "Holes")))
        with open(self.done) as f:
            self.assertNotIn(f"/downloads/{h}", f.read().splitlines())
        self.make_mp3(f"{h}/02 - zeros.flac", artist="Holes", album="Album")  # recheck re-downloaded it
        self.m.main()
        self.assertEqual(sorted(os.listdir(os.path.join(self.music, "Holes", "Album"))), ["01 - ok.mp3", "02 - zeros.mp3"])
        shutil.rmtree(os.path.join(self.music, "Holes"))

        # handled once: removing the album from the library does not bring it back
        shutil.rmtree(os.path.join(self.music, "Oasis"))
        self.m.main()
        self.assertEqual(self.files(), [])

        # an album already in the library is never overwritten
        os.makedirs(os.path.join(self.music, "Air", "Moon Safari"))
        touch(os.path.join(self.music, "Air", "Moon Safari", "mine.mp3"), b"keep")
        self.make_mp3("Air - Moon Safari/01.mp3", artist="Air", album="Moon Safari")
        self.finish("Air - Moon Safari")
        self.m.main()
        self.assertEqual(self.files(), ["Air/Moon Safari/mine.mp3"])


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "ffmpeg not installed")
class OnlineCoverEndToEnd(Library):
    def setUp(self):
        super().setUp()
        self.deezer = FakeDeezer([("Le Chant des sirènes", "Orelsan")])
        self.env = {
            "DOWNLOADS": self.downloads, "CONTAINER_DOWNLOADS": "/downloads", "FINISHED_LIST": self.finished,
            "DONE_LIST": self.done, "MUSIC_ROOT": self.music, "STAGING": os.path.join(self.root, "incoming"),
            "SCAN_URL": "http://127.0.0.1:9/scan", "REQUIRE_MOUNTED": "0", "DEEZER_SEARCH_URL": self.deezer.search,
            "DEEZER_PACING_S": "0",
        }

    def tearDown(self):
        self.deezer.close()
        super().tearDown()

    def test_import_fetches_a_missing_cover(self):
        t = "Orelsan - Le Chant Des Sirenes (2011)"
        self.make_mp3(f"{t}/01-raelsan.mp3", artist="Orelsan", album="Le Chant Des Sirènes")
        self.finish(t)
        load({**self.env, "COVERS_ONLINE": "0"}).main()  # off by default: nothing sent
        self.assertEqual(self.deezer.queries, [])
        self.assertEqual(self.files(), ["Orelsan/Le Chant Des Sirènes/01-raelsan.mp3"])
        shutil.rmtree(os.path.join(self.music, "Orelsan"))
        os.remove(self.done)
        load({**self.env, "COVERS_ONLINE": "1"}).main()
        self.assertEqual(self.files(), ["Orelsan/Le Chant Des Sirènes/01-raelsan.mp3",
                                        "Orelsan/Le Chant Des Sirènes/cover.jpg"])
        self.assertEqual(len(self.deezer.queries), 1)

    def test_import_keeps_the_torrent_cover(self):
        t = "Orelsan - Le Chant Des Sirenes (2011)"
        self.make_mp3(f"{t}/01-raelsan.mp3", artist="Orelsan", album="Le Chant Des Sirènes")
        touch(os.path.join(self.downloads, t, "folder.jpg"))
        self.finish(t)
        load({**self.env, "COVERS_ONLINE": "1"}).main()
        self.assertIn("Orelsan/Le Chant Des Sirènes/folder.jpg", self.files())
        self.assertEqual(self.deezer.queries, [])

    def library_mp3(self, rel, **tags):
        self.make_mp3("x/t.mp3", **tags)
        os.makedirs(os.path.dirname(os.path.join(self.music, rel)), exist_ok=True)
        shutil.move(os.path.join(self.downloads, "x", "t.mp3"), os.path.join(self.music, rel))

    def test_cover_option_on_a_library_album(self):
        album = os.path.join(self.music, "Orelsan", "Le Chant Des Sirènes")
        self.library_mp3("Orelsan/Le Chant Des Sirènes/CD1/01-raelsan.mp3", artist="Orelsan", album="Le Chant Des Sirènes")
        m = load(self.env)  # --cover is asked by hand: COVERS_ONLINE not needed
        m.cover_main([os.path.join(album, "CD1")])  # a CD folder stands for the album folder
        self.assertTrue(os.path.exists(os.path.join(album, "cover.jpg")))
        m.cover_main([album])  # has one now: no new request
        self.assertEqual(len(self.deezer.queries), 1)

    def test_cover_option_ignores_other_albums_images(self):
        # tracks right in the artist folder, another album (with its cover) in a sub-folder
        self.library_mp3("Orelsan/01.mp3", artist="Orelsan", album="Le Chant Des Sirènes")
        self.library_mp3("Orelsan/Other/01.mp3", artist="Orelsan", album="Other")
        touch(os.path.join(self.music, "Orelsan", "Other", "cover.jpg"))
        load(self.env).cover_main([os.path.join(self.music, "Orelsan")])
        self.assertTrue(os.path.exists(os.path.join(self.music, "Orelsan", "cover.jpg")))


if __name__ == "__main__":
    unittest.main()
