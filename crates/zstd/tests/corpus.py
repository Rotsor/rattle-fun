#!/usr/bin/env python3
"""Fetches the files that `tune.py` measures on, as `../TUNING.md` describes them.

Usage, from crates/:

    python3 -I zstd/tests/corpus.py            # fetch what is missing, check everything
    python3 -I zstd/tests/corpus.py --list     # the corpus by set and kind, from the manifest
    python3 -I zstd/tests/corpus.py --final    # THE TEST SET. Once, after the design is frozen

The files go to `rattle-fun/corpus/` (`--to`): `downloads/` as they came, `development/KIND/NAME`,
`validation/KIND/NAME`, and `manifest.json` with each file's kind, set, source, size and SHA-256.

Each download has a URL of a fixed version where the site has one, and `corpus.lock.json`, next to
this script, has the SHA-256 of each download and each file made from it. Anything else is an
error. `--pin` adds what the lock doesn't have yet; it never changes what it has.

Downloads are data: they are unpacked in memory by the parts of the standard library that read
these formats, only the members named here are kept, as files that aren't executable, and nothing
from them is run.

A source (`FILES`' first column of names: a site, a repository, a book collection) is in one set
only, and the script checks that. Debian's packages count as a source each, and no program is in
both sets, whatever its architecture.
"""

import argparse
import gzip
import hashlib
import io
import json
import lzma
import os
import struct
import subprocess
import sys
import tarfile
import urllib.request
import zipfile
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
WORKSPACE = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
LOCK = os.path.join(HERE, "corpus.lock.json")

DEBIAN = "https://snapshot.debian.org/archive/debian/20240101T000000Z/pool/main/"
RATTLE_COMMIT = "3237c1496bb7566637d2bacf51c67d8c984d4e56"


def github(repo, commit):
    return f"https://raw.githubusercontent.com/{repo}/{commit}/"


SIMDJSON = github("simdjson/simdjson-data", "4197c425e857f0ec38e89822fdd0bd9ea21f4daf") + "jsonexamples/"
FTE = github("fivethirtyeight/data", "4c1ff5e3aef1816ae04af63218015066e186c147")
LOGHUB = github("logpai/loghub", "dd61d0952749ee7963bde24220d1be5ede023033")
CHINOOK = github("lerocha/chinook-database", "7f67772503d71ba90f19283c38e93923addb43fa")
SAKILA = github("bradleygrant/sakila-sqlite3", "9394b42d13888c3d3d3d56cd7e9c84fadafb71c7")
NORTHWIND = github("jpwhite3/northwind-SQLite3", "4f56e7f5906dfd23b25244c5bfe8fb5da6402efd")
EARTH = github("nvkelso/natural-earth-vector", "ca96624a56bd078437bca8184e78163e5039ad19")
CLDR = github("unicode-org/cldr-json", "7d2b9cb11cec08f4d333ad73209deb3df0711c3b") + "cldr-json/"
VEGA = github("vega/vega-datasets", "26a83be04c055de257b9807d189a8ee409a14935") + "data/"
FLIGHTS = github("tidyverse/nycflights13", "df98ef215aa8216fe0838a0b8ac5bada646d814c") + "data-raw/"
ELASTIC = github("elastic/examples", "6d86454ebb7a850bcd7e80abe86fe683370018a6")
MAXMIND = github("maxmind/MaxMind-DB", "139cf97d91ce0580741f7466a7eb34acc83ae940") + "test-data/"
BIOPYTHON = github("biopython/biopython", "9692b81eb38688ac3f2ec6bbe02f39e090d95132") + "Tests/"
BERT = "https://huggingface.co/prajjwal1/bert-tiny/resolve/6f75de8b60a9f8a2fdf7b69cbd86d9e64bcb3837/"
GUTENBERG = "https://www.gutenberg.org/cache/epub/"
EUROPARL = "https://www.statmt.org/europarl/v7/bg-en.tgz"
SIPI = "https://sipi.usc.edu/database/download.php?vol="
PYDOC = "https://www.python.org/ftp/python/doc/3.11.4/python-3.11.4-docs-html.zip"
NASA = "ftp://ita.ee.lbl.gov/traces/NASA_access_log_Jul95.gz"
NCBI = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?db=nuccore&rettype=fasta&retmode=text&id="
UCSC = "https://hgdownload.soe.ucsc.edu/goldenPath/"
LUA = "https://www.lua.org/ftp/lua-5.4.6.tar.gz"
REDIS = "https://download.redis.io/releases/redis-7.2.4.tar.gz"
TERRAIN = "https://s3.amazonaws.com/elevation-tiles-prod/skadi/"

K, M = 1000, 1000 * 1000
D, V = "development", "validation"

# (set, kind, name, source, url, how, (offset, length) or None for the whole file). `how` is None
# for the file as downloaded, or how to get a part out: see `extract`. Lengths cut long files, so
# that a run takes minutes.
FILES = [
    # ---- development
    (D, "prose", "moby-dick.en.txt", "Project Gutenberg", GUTENBERG + "2701/pg2701.txt", None, None),
    (D, "prose", "les-miserables-1.fr.txt", "Project Gutenberg", GUTENBERG + "17489/pg17489.txt", None, None),
    (D, "prose", "faust.de.txt", "Project Gutenberg", GUTENBERG + "2229/pg2229.txt", None, None),
    (D, "prose", "verwandlung.de.txt", "Project Gutenberg", GUTENBERG + "22367/pg22367.txt", None, (0, 60 * K)),
    (D, "prose", "moby-dick.24k.txt", "Project Gutenberg", GUTENBERG + "2701/pg2701.txt", None, (500 * K, 24 * K)),
    (D, "prose", "les-miserables-1.8k.txt", "Project Gutenberg", GUTENBERG + "17489/pg17489.txt", None, (300 * K, 8 * K)),

    (D, "source", "rattle-text.8m", "Rattle", "local:rattle-text", None, (0, 8 * M)),
    (D, "source", "rattle-text.40k", "Rattle", "local:rattle-text", None, (3 * M, 40 * K)),
    (D, "source", "rattle-text.10k", "Rattle", "local:rattle-text", None, (5 * M, 10 * K)),
    (D, "source", "lua-lvm.c", "Lua", LUA, "tar:lua-5.4.6/src/lvm.c", None),
    (D, "source", "lua-linit.c", "Lua", LUA, "tar:lua-5.4.6/src/loadlib.c", None),
    (D, "source", "lua.tar", "Lua", LUA, "gunzip", None),
    (D, "source", "jquery.js", "jQuery", "https://code.jquery.com/jquery-3.7.1.js", None, None),
    (D, "source", "jquery.min.js", "jQuery", "https://code.jquery.com/jquery-3.7.1.min.js", None, None),

    (D, "json", "gsoc-2018.json", "simdjson-data", SIMDJSON + "gsoc-2018.json", None, None),
    (D, "json", "marine_ik.json", "simdjson-data", SIMDJSON + "marine_ik.json", None, None),
    (D, "json", "citm_catalog.json", "simdjson-data", SIMDJSON + "citm_catalog.json", None, None),
    (D, "json", "update-center.json", "simdjson-data", SIMDJSON + "update-center.json", None, None),
    (D, "json", "apache_builds.json", "simdjson-data", SIMDJSON + "apache_builds.json", None, None),
    (D, "json", "github_events.json", "simdjson-data", SIMDJSON + "github_events.json", None, None),
    (D, "json", "twitter_timeline.json", "simdjson-data", SIMDJSON + "twitter_timeline.json", None, None),
    (D, "json", "github_events.6k.json", "simdjson-data", SIMDJSON + "github_events.json", None, (20 * K, 6 * K)),

    (D, "csv", "surnames.csv", "FiveThirtyEight", FTE + "most-common-name/surnames.csv", None, (0, 4 * M)),
    (D, "csv", "classic-rock.csv", "FiveThirtyEight", FTE + "classic-rock/classic-rock-raw-data.csv", None, None),
    (D, "csv", "comic-characters.csv", "FiveThirtyEight", FTE + "comic-characters/marvel-wikia-data.csv", None, None),
    (D, "csv", "region-survey.csv", "FiveThirtyEight", FTE + "region-survey/SOUTH.csv", None, None),
    (D, "csv", "surnames.50k.csv", "FiveThirtyEight", FTE + "most-common-name/surnames.csv", None, (6 * M, 50 * K)),
    (D, "csv", "classic-rock.12k.csv", "FiveThirtyEight", FTE + "classic-rock/classic-rock-raw-data.csv", None, (2 * M, 12 * K)),

    (D, "logs", "nasa-http.log", "NASA HTTP (Internet Traffic Archive)", NASA, "gunzip", (0, 8 * M)),
    (D, "logs", "openstack.log", "Loghub", LOGHUB + "OpenStack/OpenStack_2k.log", None, None),
    (D, "logs", "hdfs.log", "Loghub", LOGHUB + "HDFS/HDFS_2k.log", None, None),
    (D, "logs", "android.log", "Loghub", LOGHUB + "Android/Android_2k.log", None, None),
    (D, "logs", "windows.60k.log", "Loghub", LOGHUB + "Windows/Windows_2k.log", None, (0, 60 * K)),
    (D, "logs", "ssh.16k.log", "Loghub", LOGHUB + "OpenSSH/OpenSSH_2k.log", None, (0, 16 * K)),
    (D, "logs", "spark.5k.log", "Loghub", LOGHUB + "Spark/Spark_2k.log", None, (0, 5 * K)),

    (D, "markup", "wikipedia.xml", "Wikipedia (enwik8)", "http://mattmahoney.net/dc/enwik8.zip", "zip:enwik8", (0, 8 * M)),
    (D, "markup", "wikipedia.90k.xml", "Wikipedia (enwik8)", "http://mattmahoney.net/dc/enwik8.zip", "zip:enwik8", (50 * M, 90 * K)),
    (D, "markup", "genindex-all.html", "Python documentation", PYDOC, "zip:python-3.11.4-docs-html/genindex-all.html", None),
    (D, "markup", "library-os.html", "Python documentation", PYDOC, "zip:python-3.11.4-docs-html/library/os.html", None),
    (D, "markup", "library-zlib.html", "Python documentation", PYDOC, "zip:python-3.11.4-docs-html/library/zlib.html", None),
    (D, "markup", "library-this.html", "Python documentation", PYDOC, "zip:python-3.11.4-docs-html/library/sched.html", None),

    (D, "x86", "antt.3m", "AnTT", "local:antt", None, (0, 3 * M)),
    (D, "x86", "python3.11", "Debian python3.11", DEBIAN + "p/python3.11/python3.11-minimal_3.11.2-6_amd64.deb", "deb:./usr/bin/python3.11", None),
    (D, "x86", "libsqlite3.so", "Debian sqlite3", DEBIAN + "s/sqlite3/libsqlite3-0_3.40.1-2_amd64.deb", "deb:./usr/lib/x86_64-linux-gnu/libsqlite3.so.0.8.6", None),
    (D, "x86", "ls", "Debian coreutils", DEBIAN + "c/coreutils/coreutils_9.1-1_amd64.deb", "deb:./bin/ls", None),
    (D, "x86", "cat", "Debian coreutils", DEBIAN + "c/coreutils/coreutils_9.1-1_amd64.deb", "deb:./bin/cat", None),
    (D, "x86", "libgcc_s.so", "Debian libgcc", DEBIAN + "g/gcc-12/libgcc-s1_12.2.0-14_amd64.deb", "deb:./lib/x86_64-linux-gnu/libgcc_s.so.1", None),

    (D, "database", "sakila.sqlite", "Sakila", SAKILA + "sakila_master.db", None, None),
    (D, "database", "chinook.sqlite", "Chinook", CHINOOK + "ChinookDatabase/DataSources/Chinook_Sqlite.sqlite", None, None),
    (D, "database", "countries.dbf", "Natural Earth", EARTH + "110m_cultural/ne_110m_admin_0_countries.dbf", None, None),
    (D, "database", "populated-places.dbf", "Natural Earth", EARTH + "110m_cultural/ne_110m_populated_places_simple.dbf", None, None),
    (D, "database", "chinook.64k", "Chinook", CHINOOK + "ChinookDatabase/DataSources/Chinook_Sqlite.sqlite", None, (512 * 1024, 64 * 1024)),
    (D, "database", "sakila.16k", "Sakila", SAKILA + "sakila_master.db", None, (3 * 1024 * 1024, 16 * 1024)),

    # big-endian 16-bit heights, 32-bit floats of a neural network, 64-bit floats of coastlines
    (D, "numeric", "heights.int16", "Mapzen terrain tiles", TERRAIN + "N46/N46E007.hgt.gz", "gunzip", (0, 5 * M)),
    (D, "numeric", "bert-tiny.float32", "bert-tiny", BERT + "pytorch_model.bin", None, (4 * M, 2 * M)),
    (D, "numeric", "coastline-50m.float64", "Natural Earth", EARTH + "50m_physical/ne_50m_coastline.shp", None, None),
    (D, "numeric", "coastline-110m.float64", "Natural Earth", EARTH + "110m_physical/ne_110m_coastline.shp", None, None),
    (D, "numeric", "heights.28k.int16", "Mapzen terrain tiles", TERRAIN + "N46/N46E007.hgt.gz", "gunzip", (12 * M, 28 * K)),

    (D, "compressed", "lua.tar.gz", "Lua", LUA, None, None),
    (D, "compressed", "python-docs.zip", "Python documentation", PYDOC, None, (4 * M, 2 * M)),
    (D, "compressed", "example.jpg", "Wikimedia Commons", "https://upload.wikimedia.org/wikipedia/commons/a/a9/Example.jpg", None, None),
    (D, "compressed", "coreutils.deb.60k", "Debian coreutils", DEBIAN + "c/coreutils/coreutils_9.1-1_amd64.deb", None, (1 * M, 60 * K)),

    # ---- validation: new examples of eight of these kinds
    (V, "prose", "europarl.bg.txt", "Europarl", EUROPARL, "tar:europarl-v7.bg-en.bg", (0, 4 * M)),
    (V, "prose", "europarl.en.txt", "Europarl", EUROPARL, "tar:europarl-v7.bg-en.en", (20 * M, 2 * M)),
    (V, "prose", "europarl.bg.30k.txt", "Europarl", EUROPARL, "tar:europarl-v7.bg-en.bg", (30 * M, 30 * K)),
    (V, "prose", "europarl.en.7k.txt", "Europarl", EUROPARL, "tar:europarl-v7.bg-en.en", (30 * M, 7 * K)),
    (V, "prose", "rfc2616.txt", "RFC Editor", "https://www.rfc-editor.org/rfc/rfc2616.txt", None, None),
    (V, "prose", "rfc1951.txt", "RFC Editor", "https://www.rfc-editor.org/rfc/rfc1951.txt", None, None),

    # from src/ on: deps/ before it has a Lua, and development has one
    (V, "source", "redis-src.tar", "Redis", REDIS, "gunzip", (6354944, 6 * M)),
    (V, "source", "redis-server.c", "Redis", REDIS, "tar:redis-7.2.4/src/server.c", None),
    (V, "source", "redis-dict.c", "Redis", REDIS, "tar:redis-7.2.4/src/dict.c", None),
    (V, "source", "redis-adlist.c", "Redis", REDIS, "tar:redis-7.2.4/src/adlist.c", None),
    (V, "source", "three.js", "three.js", github("mrdoob/three.js", "r150") + "build/three.js", None, None),

    (V, "json", "flights-200k.json", "Vega datasets", VEGA + "flights-200k.json", None, (0, 4 * M)),
    (V, "json", "movies.json", "Vega datasets", VEGA + "movies.json", None, None),
    (V, "json", "annotations.te.json", "Unicode CLDR", CLDR + "cldr-annotations-derived-full/annotationsDerived/te/annotations.json", None, None),
    (V, "json", "cars.json", "Vega datasets", VEGA + "cars.json", None, None),
    (V, "json", "flare.json", "Vega datasets", VEGA + "flare.json", None, None),
    (V, "json", "volcano.json", "Vega datasets", VEGA + "volcano.json", None, (0, 9 * K)),

    (V, "csv", "weather.csv", "nycflights13", FLIGHTS + "weather.csv", None, None),
    (V, "csv", "planes.csv", "nycflights13", FLIGHTS + "planes.csv", None, None),
    (V, "csv", "zipcodes.csv", "Vega datasets", VEGA + "zipcodes.csv", None, None),
    (V, "csv", "birdstrikes.csv", "Vega datasets", VEGA + "birdstrikes.csv", None, None),
    (V, "csv", "seattle-weather.csv", "Vega datasets", VEGA + "seattle-weather.csv", None, None),
    (V, "csv", "disasters.csv", "Vega datasets", VEGA + "disasters.csv", None, None),

    (V, "logs", "nginx.log", "Elastic examples", ELASTIC + "Common%20Data%20Formats/nginx_logs/nginx_logs", None, (0, 5 * M)),
    (V, "logs", "auth.log", "Elastic examples", ELASTIC + "Machine%20Learning/Security%20Analytics%20Recipes/suspicious_login_activity/data/auth.log", None, None),
    (V, "logs", "kafka-gc.log", "Elastic examples", ELASTIC + "Miscellaneous/kafka_monitoring/filebeat_monitoring/logs/kafka1/logs/kafkaServer-gc.log", None, None),
    (V, "logs", "kafka-state.80k.log", "Elastic examples", ELASTIC + "Miscellaneous/kafka_monitoring/filebeat_monitoring/logs/kafka2/logs/state-change.log", None, (0, 80 * K)),
    (V, "logs", "kafka-server.log", "Elastic examples", ELASTIC + "Miscellaneous/kafka_monitoring/filebeat_monitoring/logs/kafka2/logs/server.log", None, None),

    (V, "markup", "html5.html", "W3C", "https://www.w3.org/TR/2014/REC-html5-20141028/single-page.html", None, None),
    (V, "markup", "html5.70k.html", "W3C", "https://www.w3.org/TR/2014/REC-html5-20141028/single-page.html", None, (2 * M, 70 * K)),
    (V, "markup", "mime-types.xml", "Debian shared-mime-info", DEBIAN + "s/shared-mime-info/shared-mime-info_2.2-1_amd64.deb", "deb:./usr/share/mime/packages/freedesktop.org.xml", None),
    (V, "markup", "mime-types.11k.xml", "Debian shared-mime-info", DEBIAN + "s/shared-mime-info/shared-mime-info_2.2-1_amd64.deb", "deb:./usr/share/mime/packages/freedesktop.org.xml", (1 * M, 11 * K)),

    (V, "x86", "restic", "Debian restic", DEBIAN + "r/restic/restic_0.14.0-1+b5_amd64.deb", "deb:./usr/bin/restic", (0, 6 * M)),
    (V, "x86", "git", "Debian git", DEBIAN + "g/git/git_2.39.2-1.1_amd64.deb", "deb:./usr/bin/git", None),
    (V, "x86", "libarchive.so", "Debian libarchive", DEBIAN + "liba/libarchive/libarchive13_3.6.2-1_amd64.deb", "deb:./usr/lib/x86_64-linux-gnu/libarchive.so.13.6.2", None),
    (V, "x86", "less", "Debian less", DEBIAN + "l/less/less_590-2_amd64.deb", "deb:./usr/bin/less", None),
    (V, "x86", "file", "Debian file", DEBIAN + "f/file/file_5.44-3_amd64.deb", "deb:./usr/bin/file", None),

    (V, "database", "northwind.sqlite", "Northwind", NORTHWIND + "dist/northwind.db", None, (0, 6 * M)),
    (V, "database", "northwind.32k", "Northwind", NORTHWIND + "dist/northwind.db", None, (12 * 1024 * 1024, 32 * 1024)),
    (V, "database", "isp.mmdb", "MaxMind", MAXMIND + "GeoIP2-ISP-Test.mmdb", None, None),
    (V, "database", "city.mmdb", "MaxMind", MAXMIND + "GeoIP2-City-Test.mmdb", None, None),

    # ---- and three kinds that development lacks
    (V, "arm64", "libcrypto.so", "Debian openssl", DEBIAN + "o/openssl/libssl3_3.0.11-1~deb12u2_arm64.deb", "deb:./usr/lib/aarch64-linux-gnu/libcrypto.so.3", None),
    (V, "arm64", "bash", "Debian bash", DEBIAN + "b/bash/bash_5.2.15-2+b2_arm64.deb", "deb:./bin/bash", None),
    (V, "arm64", "busybox", "Debian busybox", DEBIAN + "b/busybox/busybox-static_1.35.0-4+b3_arm64.deb", "deb:./bin/busybox", None),
    (V, "arm64", "dash", "Debian dash", DEBIAN + "d/dash/dash_0.5.12-2_arm64.deb", "deb:./bin/dash", None),
    (V, "arm64", "libbz2.so", "Debian bzip2", DEBIAN + "b/bzip2/libbz2-1.0_1.0.8-5+b1_arm64.deb", "deb:./lib/aarch64-linux-gnu/libbz2.so.1.0.4", None),

    (V, "image", "aerial-3.2.25.tiff", "USC-SIPI", SIPI + "aerials&img=3.2.25", None, None),
    (V, "image", "aerial-2.2.01.tiff", "USC-SIPI", SIPI + "aerials&img=2.2.01", None, None),
    (V, "image", "misc-4.2.03.tiff", "USC-SIPI", SIPI + "misc&img=4.2.03", None, None),
    (V, "image", "misc-5.1.09.tiff", "USC-SIPI", SIPI + "misc&img=5.1.09", None, None),
    (V, "image", "kodim01.ppm", "Kodak", "https://r0k.us/graphics/kodak/kodak/kodim01.png", "png", None),
    (V, "image", "kodim23.ppm", "Kodak", "https://r0k.us/graphics/kodak/kodak/kodim23.png", "png", None),

    (V, "genomic", "yeast.fa", "UCSC sacCer3", UCSC + "sacCer3/bigZips/sacCer3.fa.gz", "gunzip", (0, 4 * M)),
    (V, "genomic", "yeast.2bit", "UCSC sacCer3", UCSC + "sacCer3/bigZips/sacCer3.2bit", None, (0, 1 * M)),
    (V, "genomic", "chloroplast.gb", "Biopython", BIOPYTHON + "GenBank/NC_000932.gb", None, None),
    (V, "genomic", "reads.sam", "Biopython", BIOPYTHON + "SamBam/ex1.sam", None, None),
    (V, "genomic", "sars-cov-2.fa", "NCBI", NCBI + "NC_045512.2", None, None),
    (V, "genomic", "reads.fastq", "Biopython", BIOPYTHON + "Quality/longreads_original_sanger.fastq", None, None),
]

# The sealed test set: whole, one file per member. Nothing below is fetched without `--final`, so
# their checksums aren't known here; `--final` records them in the lock. (url, how it is packed)
FINAL = [
    ("silesia", "https://sun.aei.polsl.pl/~sdeor/corpus/silesia.zip", 12),
    ("canterbury", "https://corpus.canterbury.ac.nz/resources/cantrbry.tar.gz", 11),
]


def sha(data):
    return hashlib.sha256(data).hexdigest()


class Corpus:
    def __init__(self, to, pin):
        self.to, self.pin = to, pin
        self.lock = {"downloads": {}, "files": {}}
        if os.path.exists(LOCK):
            with open(LOCK) as f:
                self.lock = json.load(f)
        self.cache = (None, None)

    def check(self, table, key, data):
        """The data is what the lock says, or new to the lock and `--pin` is given."""
        known = self.lock[table].get(key)
        if known is None and self.pin:
            self.lock[table][key] = {"sha256": sha(data), "size": len(data)}
        elif known is None:
            sys.exit(f"{key}: not in {os.path.basename(LOCK)}; see --pin")
        elif known["sha256"] != sha(data):
            sys.exit(f"{key}: SHA-256 {sha(data)}, but {known['sha256']} was pinned")

    def save_lock(self):
        with open(LOCK, "w") as f:
            json.dump(self.lock, f, indent=1, sort_keys=True)
            f.write("\n")

    def download(self, url):
        """The bytes at the URL, from `downloads/` if they are there."""
        if self.cache[0] == url:
            return self.cache[1]
        path = os.path.join(self.to, "downloads", hashlib.sha256(url.encode()).hexdigest()[:16])
        if os.path.exists(path):
            with open(path, "rb") as f:
                data = f.read()
        else:
            print("fetching", url, flush=True)
            data = local(url) if url.startswith("local:") else fetch(url)
        self.check("downloads", url, data)
        if not os.path.exists(path):
            write(path, data)
        self.cache = (url, data)
        return data


def local(url):
    """Files of this workspace that `bench.py` was tuned on before. Their checksum is pinned, and
    `downloads/` keeps a copy, since they change with Rattle."""
    if url == "local:antt":
        with open(os.path.join(WORKSPACE, "bin", "antt"), "rb") as f:
            return f.read(3 * M)
    # bench.py's text: Rattle's sources at the pinned commit, in `git ls-files` order
    git = ["git", "-C", os.path.join(WORKSPACE, "rattle")]
    names = subprocess.run(git + ["ls-tree", "-r", "-z", "--name-only", RATTLE_COMMIT], capture_output=True, check=True)
    parts, size = [], 0
    for name in names.stdout.split(b"\0"):
        if name.endswith((b".rs", b".antt", b".rt")):
            parts.append(subprocess.run(git + ["show", RATTLE_COMMIT.encode() + b":" + name], capture_output=True, check=True).stdout)
            size += len(parts[-1])
            if size >= 8 * M:
                break
    return b"".join(parts)[:8 * M]


def fetch(url):
    request = url if url.startswith("ftp:") else urllib.request.Request(url, headers={"User-Agent": "corpus-fetch/1.0"})
    with urllib.request.urlopen(request, timeout=120) as r:
        return r.read()


def write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".part", "wb") as f:
        f.write(data)
    os.chmod(path + ".part", 0o444)
    os.replace(path + ".part", path)


def extract(data, how, length):
    """A part of a download, at most about `length` bytes of it where the format allows."""
    if how is None:
        return data
    if how == "gunzip":
        with gzip.GzipFile(fileobj=io.BytesIO(data)) as f:
            return f.read(length)
    if how == "png":
        return ppm(data)
    kind, member = how.split(":", 1)
    if kind == "zip":
        with zipfile.ZipFile(io.BytesIO(data)) as f, f.open(member) as g:
            return g.read(length)
    if kind == "deb":
        data = lzma.decompress(ar_member(data, b"data.tar.xz"))
    with tarfile.open(fileobj=io.BytesIO(data)) as f:
        entry = f.getmember(member)
        if not entry.isreg():
            raise RuntimeError(f"{member} isn't a regular file")
        return f.extractfile(entry).read(length)


def ar_member(data, name):
    """A member of an `ar` archive, as a .deb is."""
    at = 8
    while at < len(data):
        size = int(data[at + 48:at + 58])
        if data[at:at + 16].rstrip(b" /") == name:
            return data[at + 60:at + 60 + size]
        at += 60 + size + size % 2
    raise RuntimeError(f"no {name.decode()} in the package")


def ppm(data):
    """An 8-bit RGB PNG, not interlaced, as a binary PPM."""
    at, idat = 8, b""
    while at < len(data):
        size, kind = struct.unpack(">I4s", data[at:at + 8])
        body = data[at + 8:at + 8 + size]
        if kind == b"IHDR":
            width, height, depth, colour, _, _, interlaced = struct.unpack(">IIBBBBB", body)
            assert (depth, colour, interlaced) == (8, 2, 0)
        elif kind == b"IDAT":
            idat += body
        at += size + 12
    raw, stride = zlib.decompress(idat), 3 * width
    above, out = bytes(stride), []
    for y in range(height):
        row = y * (stride + 1)
        method, line = raw[row], bytearray(raw[row + 1:row + 1 + stride])
        for i in range(stride):
            a = line[i - 3] if i >= 3 else 0
            b, c = above[i], above[i - 3] if i >= 3 else 0
            if method == 0:
                break
            if method == 1:
                p = a
            elif method == 2:
                p = b
            elif method == 3:
                p = (a + b) // 2
            else:
                pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                p = a if pa <= pb and pa <= pc else b if pb <= pc else c
            line[i] = (line[i] + p) & 255
        above = bytes(line)
        out.append(above)
    return b"P6\n%d %d\n255\n" % (width, height) + b"".join(out)


def one_set_each():
    """No source, URL or file name is in both sets."""
    seen = {}
    for group, _, _, source, url, _, _ in FILES:
        for key in (source, url):
            if seen.setdefault(key, group) != group:
                sys.exit(f"{key} is in both sets")


def build(corpus):
    one_set_each()
    manifest = []
    for group, kind, name, source, url, how, part in sorted(FILES, key=lambda f: (f[4], f[5] or "")):
        offset, length = part or (0, None)
        data = extract(corpus.download(url), how, None if length is None else offset + length)[offset:][:length]
        if length is not None and len(data) != length:
            sys.exit(f"{name}: only {len(data)} bytes")
        key = f"{group}/{kind}/{name}"
        corpus.check("files", key, data)
        path = os.path.join(corpus.to, key)
        if not os.path.exists(path):
            write(path, data)
        with open(path, "rb") as f:
            if f.read() != data:
                sys.exit(f"{path} was changed; delete it and run this again")
        manifest.append({"set": group, "kind": kind, "name": name, "size": len(data), "sha256": sha(data), "source": source,
                         "url": url, "member": how, "slice": part})
    manifest.sort(key=lambda f: (f["set"], f["kind"], -f["size"]))
    with open(os.path.join(corpus.to, "manifest.json"), "w") as f:
        json.dump(manifest, f, indent=1)
    if corpus.pin:
        corpus.save_lock()
    return manifest


def final(corpus):
    """The test set. See TUNING.md, "The final run"."""
    corpus.pin = True
    manifest = []
    for name, url, count in FINAL:
        data = corpus.download(url)
        if url.endswith(".zip"):
            with zipfile.ZipFile(io.BytesIO(data)) as f:
                members = [(n, f.read(n)) for n in f.namelist() if not n.endswith("/")]
        else:
            with tarfile.open(fileobj=io.BytesIO(data)) as f:
                members = [(m.name, f.extractfile(m).read()) for m in f.getmembers() if m.isreg()]
        if len(members) != count:
            sys.exit(f"{name} has {len(members)} files, not {count}")
        for member, body in members:
            member = os.path.basename(member)
            corpus.check("files", f"test/{name}/{member}", body)
            write(os.path.join(corpus.to, "test", name, member), body)
            manifest.append({"set": "test", "kind": name, "name": member, "size": len(body), "sha256": sha(body),
                             "source": name, "url": url, "member": member, "slice": None})
    with open(os.path.join(corpus.to, "manifest.test.json"), "w") as f:
        json.dump(manifest, f, indent=1)
    corpus.save_lock()


def show(manifest):
    kinds = {}
    for f in manifest:
        kinds.setdefault((f["set"], f["kind"]), []).append(f)
    total = 0
    for (group, kind), files in kinds.items():
        size = sum(f["size"] for f in files)
        total += size
        print(f"{group:11} {kind:10} {len(files):2} files {size / 1e6:6.1f} MB, {min(f['size'] for f in files) / 1e3:.0f} KB to "
              f"{max(f['size'] for f in files) / 1e6:.2f} MB; {', '.join(sorted({f['source'] for f in files}))}")
    print(f"{len(manifest)} files, {total / 1e6:.1f} MB")


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--to", default=os.path.join(WORKSPACE, "corpus"), help="the corpus's folder")
    parser.add_argument("--pin", action="store_true", help="add new downloads and files to the lock")
    parser.add_argument("--list", action="store_true", help="only print the manifest's summary")
    parser.add_argument("--final", action="store_true",
                        help="fetch the sealed test set. Only once the code is frozen: see TUNING.md")
    args = parser.parse_args()
    if args.list:
        with open(os.path.join(args.to, "manifest.json")) as f:
            show(json.load(f))
        return
    corpus = Corpus(args.to, args.pin)
    if args.final:
        final(corpus)
        return
    try:
        show(build(corpus))
    finally:
        if args.pin:
            corpus.save_lock()


if __name__ == "__main__":
    main()
