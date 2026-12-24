#!/usr/bin/env python3
"""Fetches the files that `tune.py` measures on, as `../TUNING.md` describes them.

Usage, from crates/:

    python3 -I zstd/tests/corpus.py            # fetch what is missing, check everything
    python3 -I zstd/tests/corpus.py --list     # the corpus by set and kind, from the manifest
    python3 -I zstd/tests/corpus.py --final    # THE TEST SET. Once, after the design is frozen

    python3 -I zstd/tests/corpus.py --compare  # how much each file of validation3 shares with the others

The files go to `rattle-fun/corpus/` (`--to`): `downloads/` as they came, `development/KIND/NAME`,
`validation/KIND/NAME`, `validation2/KIND/NAME`, `validation3/KIND/NAME`, and `manifest.json` with each
file's kind, set, source, size and SHA-256. Since phase 9 of TUNING.md, `validation` is the second half of
the development files, under its old name. `validation2` was the validation set of phases 9 and 10, and
`validation3` is the one of the retest after them.

Each download has a URL of a fixed version where the site has one, and `corpus.lock.json`, next to
this script, has the SHA-256 of each download and each file made from it. Anything else is an
error. `--pin` adds what the lock doesn't have yet; it never changes what it has.

Downloads are data: they are unpacked in memory by the parts of the standard library that read
these formats, only the members named here are kept, as files that aren't executable, and nothing
from them is run.

A source (`FILES`' first column of names: a site, a repository, a book collection) is in one set
only, and the script checks that. Debian's packages count as a source each, and no program is in
two sets, whatever its architecture.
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
HF = "https://huggingface.co/"
AOZORA = github("aozorahack/aozorabunko_text", "0984f7dc18a2270bdfd2ff99bf14fd1b3ebb4f65") + "cards/"
LINUX = "https://raw.githubusercontent.com/torvalds/linux/v6.6/"
GOLANG = github("golang/go", "e4ef5a2941fbe65c5157153d13fd6fcc334d6ed0") + "src/"
COUNTRIES = github("mledoze/countries", "b308798e6a52c231b192eec2fcefeb886a7e16bc")
GEOJSON = github("johan/world.geo.json", "34c96bba9c07d2ceb30696c599bb51a5b939b20f")
OWID = github("owid/co2-data", "7c2082bcb5a4d340aa8b32a3374c68743848e2b0")
SEABORN = github("mwaskom/seaborn-data", "71e2436a092d714350de0fc409ca8a8714e7e78f")
PGBADGER = github("darold/pgbadger", "67a3ae6e1c19aa2795b9325434c4a9f70221784d") + "t/fixtures/"
NODE = "https://nodejs.org/docs/v20.10.0/api/"
RUSTDOC = "https://doc.rust-lang.org/1.70.0/std/"
GEOPACKAGE = "https://www.geopackage.org/data/"
CENSUS = "https://www2.census.gov/geo/tiger/GENZ2018/shp/cb_2018_us_county_500k.zip"
MINILM = HF + "sentence-transformers/all-MiniLM-L6-v2/resolve/main/model.safetensors"
ESC50 = github("karolpiczak/ESC-50", "33c8ce9eb2cf0b1c2f8bcf322eb349b6be34dbb6") + "audio/"
DIGITS = github("Jakobovski/free-spoken-digit-dataset", "26eb9aaf76e81b692f806f9140c2d2777410d7a1") + "recordings/"
GDAL = github("OSGeo/gdal", "eccd3e61da9b54e1767c127cef9cbcf8da9a760f") + "autotest/gdrivers/data/"
SKIMAGE = github("scikit-image/scikit-image", "e880b51bfb60ce339cb3931851cd035d15133519") + "src/_skimage2/data/"
PICARD = github("broadinstitute/picard", "40c3e2b56197bc581008f0bebb66ce81a55671e3") + "testdata/picard/"
IGV = github("igvteam/igv.js", "e9c7e3840bcba9ae2efd19b81d22dd19c333a242") + "test/data/"
ENSEMBL = "https://ftp.ensembl.org/pub/release-110/fasta/caenorhabditis_elegans/dna/"
NLTK = github("nltk/nltk_data", "550b6625bcef1f2abff2ff770a5a0d272c9c6b2a") + "packages/corpora/"
UCI = "https://archive.ics.uci.edu/ml/machine-learning-databases/"
ZEEK = github("brimdata/zed-sample-data", "8da0758e1ee1a8f94895d640a7646fd2c27ca803") + "zeek-default/"
WEBSCANS = github("ocatak/apache-http-logs", "9c4bdf5d9cdabe1b8716a9068a0faa4c55dcdbd6")
SNI = "https://api.nuget.org/v3-flatcontainer/microsoft.data.sqlclient.sni.runtime/5.1.1/microsoft.data.sqlclient.sni.runtime.5.1.1.nupkg"
SAMPLE_DATABASES = github("codecrafters-io/sample-sqlite-databases", "6805601903957406acf80a1d575bdfa6cf304321")
PHYSIONET = "https://physionet.org/files/"
LAS = github("PDAL/PDAL", "0f3cc5d740d8baed0fd7dbf522aa30c63c9e024a") + "test/data/las/"
NFCORE = github("nf-core/test-datasets", "ad90eb2b6185ac34ecd214051e88cab18a91cb94") + "data/genomics/homo_sapiens/"
OPENCV = github("opencv/opencv", "3b97711e5f3006badbf7a6bd03fc7fc9f192571b") + "samples/data/"
LIBTIFF = "https://download.osgeo.org/libtiff/pics-3.8.0.tar.gz"
EBI = "https://ftp.ebi.ac.uk/pub/databases/"
TERRAIN = "https://s3.amazonaws.com/elevation-tiles-prod/skadi/"

K, M = 1000, 1000 * 1000
D, V, W, X = "development", "validation", "validation2", "validation3"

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

    # ---- validation2, the validation set since phase 9: all kinds of the above, from other sources
    (W, "prose", "tinystories.txt", "TinyStories", HF + "datasets/roneneldan/TinyStories/resolve/main/TinyStories-valid.txt", None, (0, 4 * M)),
    (W, "prose", "tinystories.45k.txt", "TinyStories", HF + "datasets/roneneldan/TinyStories/resolve/main/TinyStories-valid.txt", None, (12 * M, 45 * K)),
    (W, "prose", "aozora-2246.ja.txt", "Aozora Bunko", AOZORA + "000168/files/2246_ruby_3821/2246_ruby_3821.txt", None, None),
    (W, "prose", "aozora-2084.25k.ja.txt", "Aozora Bunko", AOZORA + "000129/files/2084_ruby_17360/2084_ruby_17360.txt", None, (400 * K, 25 * K)),
    (W, "prose", "gpl-3.0.txt", "SPDX", "https://raw.githubusercontent.com/spdx/license-list-data/v3.22/text/GPL-3.0-only.txt", None, None),
    (W, "prose", "refcount.rst", "Linux", LINUX + "Documentation/core-api/refcount-vs-atomic.rst", None, None),

    (W, "source", "django.tar", "Django", "https://files.pythonhosted.org/packages/source/D/Django/Django-4.2.7.tar.gz", "gunzip", (24 * M, 6 * M)),
    (W, "source", "checker.ts", "TypeScript", "https://raw.githubusercontent.com/microsoft/TypeScript/v5.2.2/src/compiler/checker.ts", None, (0, 2 * M)),
    (W, "source", "sched-core.c", "Linux", LINUX + "kernel/sched/core.c", None, None),
    (W, "source", "http-server.go", "Go", GOLANG + "net/http/server.go", None, None),
    (W, "source", "sort.go", "Go", GOLANG + "sort/sort.go", None, None),
    (W, "source", "d3.js", "D3", "https://cdn.jsdelivr.net/npm/d3@7.8.5/dist/d3.js", None, None),

    (W, "json", "github-api.json", "GitHub REST description", github("github/rest-api-description", "969698b2f8d0d511d3ed208a3868d0772d4f5df6") + "descriptions/api.github.com/api.github.com.json", None, (0, 4 * M)),
    (W, "json", "countries.json", "mledoze/countries", COUNTRIES + "countries.json", None, None),
    (W, "json", "element.json", "MDN browser-compat-data", github("mdn/browser-compat-data", "c160a33c32207728056d82b28e1840b7d91e48d6") + "api/Element.json", None, None),
    (W, "json", "world.geo.json", "johan/world.geo.json", GEOJSON + "countries.geo.json", None, None),
    (W, "json", "openapi-2.json", "OpenAPI", github("OAI/OpenAPI-Specification", "4f86429f134f7e48b6351563549b4502fc69de52") + "_archive_/schemas/v2.0/schema.json", None, None),
    (W, "json", "usa.geo.json", "johan/world.geo.json", GEOJSON + "countries/USA.geo.json", None, None),

    (W, "csv", "co2.csv", "Our World in Data", OWID + "owid-co2-data.csv", None, (0, 4 * M)),
    (W, "csv", "diamonds.csv", "seaborn-data", SEABORN + "diamonds.csv", None, (0, 1500 * K)),
    (W, "csv", "taxis.csv", "seaborn-data", SEABORN + "taxis.csv", None, None),
    (W, "csv", "co2-codebook.csv", "Our World in Data", OWID + "owid-co2-codebook.csv", None, None),
    (W, "csv", "planets.csv", "seaborn-data", SEABORN + "planets.csv", None, None),
    # not its mpg.csv: Vega's cars.json, in another set, is the same table
    (W, "csv", "titanic.12k.csv", "seaborn-data", SEABORN + "titanic.csv", None, (0, 12 * K)),

    (W, "logs", "pgbouncer.log", "pgBadger", PGBADGER + "pgbouncer.log.gz", "gunzip", (0, 5 * M)),
    (W, "logs", "apache-access.log", "Linux Academy", github("linuxacademy/content-elastic-log-samples", "831c7f9af5f949f5dd234ffb566e0eb9e9fcf27f") + "access.log", None, None),
    (W, "logs", "pg-syslog.300k.log", "pgBadger", PGBADGER + "pg-syslog.2.gz", "gunzip", (0, 300 * K)),
    (W, "logs", "cnpg.60k.log", "pgBadger", PGBADGER + "cnpg.log.gz", "gunzip", (0, 60 * K)),
    (W, "logs", "azure.log", "pgBadger", PGBADGER + "azure_diag_settings.log", None, None),

    (W, "markup", "ecma262.html", "TC39", github("tc39/ecma262", "db75a09a00ea648ad4e66657162e7b43f21922f8") + "spec.html", None, None),
    (W, "markup", "node-fs.html", "Node.js documentation", NODE + "fs.html", None, None),
    (W, "markup", "rust-iterator.html", "Rust documentation", RUSTDOC + "iter/trait.Iterator.html", None, None),
    (W, "markup", "node-punycode.html", "Node.js documentation", NODE + "punycode.html", None, None),

    (W, "x86", "libavcodec.so", "Debian ffmpeg", DEBIAN + "f/ffmpeg/libavcodec59_5.1.4-0+deb12u1_amd64.deb", "deb:./usr/lib/x86_64-linux-gnu/libavcodec.so.59.37.100", (0, 5 * M)),
    (W, "x86", "ripgrep", "Debian ripgrep", DEBIAN + "r/rust-ripgrep/ripgrep_13.0.0-4+b2_amd64.deb", "deb:./usr/bin/rg", None),
    (W, "x86", "libperl.so", "Debian perl", DEBIAN + "p/perl/libperl5.36_5.36.0-7+deb12u1_amd64.deb", "deb:./usr/lib/x86_64-linux-gnu/libperl.so.5.36.0", None),
    (W, "x86", "grep", "Debian grep", DEBIAN + "g/grep/grep_3.8-5_amd64.deb", "deb:./bin/grep", None),
    (W, "x86", "tree", "Debian tree", DEBIAN + "t/tree/tree_2.1.0-1_amd64.deb", "deb:./usr/bin/tree", None),

    (W, "arm64", "postgres", "Debian postgresql", DEBIAN + "p/postgresql-15/postgresql-15_15.5-0+deb12u1_arm64.deb", "deb:./usr/lib/postgresql/15/bin/postgres", (0, 5 * M)),
    (W, "arm64", "tmux", "Debian tmux", DEBIAN + "t/tmux/tmux_3.3a-3_arm64.deb", "deb:./usr/bin/tmux", None),
    (W, "arm64", "zsh", "Debian zsh", DEBIAN + "z/zsh/zsh_5.9-4+b2_arm64.deb", "deb:./bin/zsh", None),
    (W, "arm64", "sed", "Debian sed", DEBIAN + "s/sed/sed_4.9-1_arm64.deb", "deb:./bin/sed", None),
    (W, "arm64", "hostname", "Debian hostname", DEBIAN + "h/hostname/hostname_3.23+nmu1_arm64.deb", "deb:./bin/hostname", None),

    (W, "database", "rivers.gpkg", "GeoPackage samples", GEOPACKAGE + "rivers.gpkg", None, (0, 5 * M)),
    (W, "database", "sample.accdb", "mdbtools", github("mdbtools/mdbtestdata", "5ebf2d685ec628df72f4774b78abee96a866b837") + "data/ASampleDatabase.accdb", None, None),
    (W, "database", "counties.dbf", "US Census", CENSUS, "zip:cb_2018_us_county_500k.dbf", None),
    (W, "database", "gdal-sample.gpkg", "GeoPackage samples", GEOPACKAGE + "gdal_sample.gpkg", None, None),
    (W, "database", "sample.16k.gpkg", "GeoPackage samples", GEOPACKAGE + "sample1_2.gpkg", None, (1024 * 1024, 16 * 1024)),

    # 32-bit floats of another network, 64-bit floats of borders, 16-bit sound, a grid of heights
    (W, "numeric", "minilm.float32", "all-MiniLM-L6-v2", MINILM, None, (60 * M, 3 * M)),
    (W, "numeric", "counties.float64", "US Census", CENSUS, "zip:cb_2018_us_county_500k.shp", (4 * M, 2 * M)),
    (W, "numeric", "dog.wav", "ESC-50", ESC50 + "1-100032-A-0.wav", None, None),
    (W, "numeric", "orography.nc", "GDAL tests", GDAL + "netcdf/orog_CRCM1.nc", None, None),
    (W, "numeric", "digit.wav", "Free Spoken Digits", DIGITS + "0_jackson_0.wav", None, None),

    (W, "compressed", "guava.jar", "Guava", "https://repo1.maven.org/maven2/com/google/guava/guava/32.1.3-jre/guava-32.1.3-jre.jar", None, (0, 2 * M)),
    (W, "compressed", "attention.pdf", "arXiv", "https://arxiv.org/pdf/1706.03762v7", None, (0, 1 * M)),
    (W, "compressed", "astronaut.png", "scikit-image", SKIMAGE + "astronaut.png", None, None),
    (W, "compressed", "roboto.woff2", "Roboto", "https://cdn.jsdelivr.net/npm/@fontsource/roboto@5.0.8/files/roboto-latin-400-normal.woff2", None, None),

    (W, "image", "mnist.idx", "MNIST", "https://storage.googleapis.com/cvdf-datasets/mnist/t10k-images-idx3-ubyte.gz", "gunzip", (0, 2 * M)),
    (W, "image", "motorcycle.ppm", "scikit-image", SKIMAGE + "motorcycle_left.png", "png", None),
    (W, "image", "coffee.ppm", "scikit-image", SKIMAGE + "coffee.png", "png", None),
    (W, "image", "utm.tif", "GDAL tests", GDAL + "utm.tif", None, None),
    (W, "image", "small-world.tif", "GDAL tests", GDAL + "small_world.tif", None, None),

    (W, "genomic", "worm.fa", "Ensembl", ENSEMBL + "Caenorhabditis_elegans.WBcel235.dna.chromosome.I.fa.gz", "gunzip", (0, 4 * M)),
    (W, "genomic", "mini.vcf", "Picard", PICARD + "vcf/mini.vcf", None, None),
    (W, "genomic", "aligned.fastq", "Picard", PICARD + "sam/fastq2bam/fastq-sanger/5k-30BB2AAXX.3.aligned.sam.fastq", None, None),
    (W, "genomic", "fingerprints.sam", "Picard", PICARD + "fingerprint/NA12891.over.fingerprints.noRgTag.sam", None, None),
    (W, "genomic", "cnv.vcf", "igv.js", IGV + "vcf/cnv.vcf", None, None),

    # ---- validation3, for the retest after phase 10: the same kinds, from other sources again. It has more files over 256 KB,
    # since two of the retest's three limits are on them, and more formats of pictures. Its `arm64` is
    # machine code that isn't x86's: two of its six files are for arm64
    (X, "prose", "movie-reviews.ko.tsv", "NSMC", github("e9t/nsmc", "cc0670e872d4ac27bfe36c87456783004b39ef6c") + "ratings_test.txt", None, (0, 4 * M)),
    (X, "prose", "overheard.txt", "NLTK data", NLTK + "webtext.zip", "zip:webtext/overheard.txt", None),
    (X, "prose", "firefox.txt", "NLTK data", NLTK + "webtext.zip", "zip:webtext/firefox.txt", None),
    (X, "prose", "wine.40k.txt", "NLTK data", NLTK + "webtext.zip", "zip:webtext/wine.txt", (50 * K, 40 * K)),
    (X, "prose", "rebasing.asc", "Pro Git", github("progit/progit2", "a013e3230a1207cfa5ae94d28ba7d2021063c337") + "book/03-git-branching/sections/rebasing.asc", None, None),

    (X, "source", "numpy.tar", "NumPy", "https://files.pythonhosted.org/packages/source/n/numpy/numpy-1.26.2.tar.gz", "gunzip", (24 * M, 6 * M)),
    (X, "source", "x86-lowering.cpp", "LLVM", "https://raw.githubusercontent.com/llvm/llvm-project/llvmorg-17.0.1/llvm/lib/Target/X86/X86ISelLowering.cpp", None, None),
    (X, "source", "react-dom.js", "React", "https://cdn.jsdelivr.net/npm/react-dom@18.2.0/umd/react-dom.development.js", None, None),
    (X, "source", "enum.ex", "Elixir", github("elixir-lang/elixir", "3e5c396f9fba18a9d7fc9d1871951a2fe1062c8d") + "lib/elixir/lib/enum.ex", None, None),
    (X, "source", "zend-sort.c", "PHP", "https://raw.githubusercontent.com/php/php-src/php-8.3.0/Zend/zend_sort.c", None, None),

    (X, "json", "ec2-service.json", "botocore", github("boto/botocore", "90ffd2092716bd2792a7eceb0dedfb59af833496") + "botocore/data/ec2/2016-11-15/service-2.json", None, (0, 4 * M)),
    (X, "json", "swagger.json", "Kubernetes", github("kubernetes/kubernetes", "99bf58449c7bc01d5de02b645c60b9f9ab7c2a98") + "api/openapi-spec/swagger.json", None, None),
    (X, "json", "airports.json", "mwgg/Airports", github("mwgg/Airports", "a89e4e0dda9d9878337e2da190ebe1ef1d6af705") + "airports.json", None, (0, 4 * M)),
    (X, "json", "emoji.json", "emoji-data", github("iamcal/emoji-data", "e77759c296ed37beb0dbd63908b43d8619509c6d") + "emoji.json", None, None),
    (X, "json", "package-schema.json", "SchemaStore", github("SchemaStore/schemastore", "1fb34e692305d24b5c03ca2b43eab885e815934e") + "src/schemas/json/package.json", None, None),

    (X, "csv", "covtype.csv", "UCI repository", UCI + "covtype/covtype.data.gz", "gunzip", (0, 4 * M)),
    (X, "csv", "adult.csv", "UCI repository", UCI + "adult/adult.data", None, None),
    (X, "csv", "routes.csv", "OpenFlights", github("jpatokal/openflights", "2e38b7b630b1ad1341e36357ede6eb8b8247d544") + "data/routes.dat", None, None),
    (X, "csv", "covid-deaths.csv", "JHU CSSE", github("CSSEGISandData/COVID-19", "4360e50239b4eb6b22f3a1759323748f36752177")
     + "csse_covid_19_data/csse_covid_19_time_series/time_series_covid19_deaths_global.csv", None, None),
    (X, "csv", "iris.csv", "Plotly datasets", github("plotly/datasets", "0c447c47b757ad74edecab31f0d72f849d2e67c2") + "iris.csv", None, None),

    (X, "logs", "squid.log", "SecRepo", "http://www.secrepo.com/squid/access.log.gz", "gunzip", (0, 5 * M)),
    (X, "logs", "zeek-dns.log", "Brim sample data", ZEEK + "dns.log.gz", "gunzip", (0, 4 * M)),
    (X, "logs", "acunetix.log", "ocatak/apache-http-logs", WEBSCANS + "acunetix.txt", None, None),
    (X, "logs", "netsparker.log", "ocatak/apache-http-logs", WEBSCANS + "netsparker.txt", None, None),
    (X, "logs", "fail2ban-sshd.log", "fail2ban", github("fail2ban/fail2ban", "749cbebcebb42457b0049b528e27721b779d70ac") + "fail2ban/tests/files/logs/sshd", None, None),

    (X, "markup", "vk.xml", "Khronos", github("KhronosGroup/Vulkan-Docs", "768c9c7221ea8d70b5239baab0d5aef0cdaf6002") + "xml/vk.xml", None, None),
    (X, "markup", "langref.html", "LLVM", "https://releases.llvm.org/17.0.1/docs/LangRef.html", None, None),
    (X, "markup", "iliad.grc.xml", "Perseus", github("PerseusDL/canonical-greekLit", "7d430e754771db61a4ae6dc3e79965bf937623e9")
     + "data/tlg0012/tlg001/tlg0012.tlg001.perseus-grc2.xml", None, None),
    (X, "markup", "spring-boot.pom", "Spring Boot", "https://repo1.maven.org/maven2/org/springframework/boot/spring-boot-dependencies/3.2.0/spring-boot-dependencies-3.2.0.pom", None, None),

    # from GCC (C, 32-bit), GHC, gfortran, rustc, Clang (Windows) and Microsoft's compiler
    (X, "x86", "vim.i386", "Debian vim", DEBIAN + "v/vim/vim_9.0.1378-2_i386.deb", "deb:./usr/bin/vim.basic", None),
    (X, "x86", "pandoc", "Debian pandoc", DEBIAN + "p/pandoc/pandoc_2.17.1.1-2~deb12u1_amd64.deb", "deb:./usr/bin/pandoc", (60 * M, 5 * M)),
    (X, "x86", "liblapack.so", "Debian lapack", DEBIAN + "l/lapack/liblapack3_3.11.0-2_amd64.deb", "deb:./usr/lib/x86_64-linux-gnu/lapack/liblapack.so.3.11.0", (0, 5 * M)),
    (X, "x86", "fd", "Debian fd-find", DEBIAN + "r/rust-fd-find/fd-find_8.6.0-3_amd64.deb", "deb:./usr/lib/cargo/bin/fd", None),
    (X, "x86", "putty.exe", "PuTTY", "https://the.earth.li/~sgtatham/putty/0.80/w64/putty.exe", None, None),
    (X, "x86", "sni.dll", "Microsoft.Data.SqlClient.SNI", SNI, "zip:runtimes/win-x64/native/Microsoft.Data.SqlClient.SNI.dll", None),

    # arm64 from G++ and Go; then 32-bit ARM, RISC-V, POWER and, big-endian, s390x
    (X, "arm64", "gdb.arm64", "Debian gdb", DEBIAN + "g/gdb/gdb_13.1-3_arm64.deb", "deb:./usr/bin/gdb", (0, 5 * M)),
    (X, "arm64", "podman.arm64", "Debian podman", DEBIAN + "libp/libpod/podman_4.3.1+ds1-8+b1_arm64.deb", "deb:./usr/bin/podman", (0, 5 * M)),
    (X, "arm64", "gawk.armhf", "Debian gawk", DEBIAN + "g/gawk/gawk_5.2.1-2_armhf.deb", "deb:./usr/bin/gawk", None),
    (X, "arm64", "nano.riscv64", "Debian nano", DEBIAN + "n/nano/nano_7.2-1+b1_riscv64.deb", "deb:./bin/nano", None),
    (X, "arm64", "ssh.ppc64el", "Debian openssh", DEBIAN + "o/openssh/openssh-client_9.2p1-2+deb12u2_ppc64el.deb", "deb:./usr/bin/ssh", None),
    (X, "arm64", "curl.s390x", "Debian curl", DEBIAN + "c/curl/curl_7.88.1-10+deb12u5_s390x.deb", "deb:./usr/bin/curl", None),

    (X, "database", "superheroes.sqlite", "Sample SQLite databases", SAMPLE_DATABASES + "superheroes.db", None, None),
    (X, "database", "sample.sqlite", "Sample SQLite databases", SAMPLE_DATABASES + "sample.db", None, None),
    (X, "database", "attach.duckdb", "DuckDB", github("duckdb/duckdb", "0a7e8df597f639b8e9d582962b9ae329a76e38e9") + "data/attach_test/attach.db", None, None),
    (X, "database", "wordnet.adj", "WordNet", "https://wordnetcode.princeton.edu/wn3.1.dict.tar.gz", "tar:dict/data.adj", None),
    (X, "database", "employees.sql", "Employees database", github("datacharmer/test_db", "56a76a99ec409d70764319a97fa426f7ecaa1ffe") + "load_employees.dump", None, (0, 4 * M)),

    # weights, an electroencephalogram (16 bits), an electrocardiogram (12 bits), a cloud of points, temperatures (16 bits, big-endian)
    (X, "numeric", "distilgpt2.float32", "DistilGPT2", HF + "distilbert/distilgpt2/resolve/main/model.safetensors", None, (200 * M, 3 * M)),
    (X, "numeric", "eeg.edf", "PhysioNet", PHYSIONET + "eegmmidb/1.0.0/S001/S001R01.edf", None, None),
    (X, "numeric", "ecg.dat", "PhysioNet", PHYSIONET + "mitdb/1.0.0/100.dat", None, None),
    (X, "numeric", "autzen.las", "PDAL", LAS + "autzen_trim.las", None, None),
    (X, "numeric", "colour.las", "PDAL", LAS + "1.2-with-color.las", None, None),
    (X, "numeric", "air-temperature.nc", "xarray-data", github("pydata/xarray-data", "a35297e9da2cc99c811014f0c8a4297345a5c28d") + "air_temperature.nc", None, (0, 4 * M)),

    (X, "compressed", "jq.tar.gz", "jq", "https://github.com/jqlang/jq/releases/download/jq-1.7/jq-1.7.tar.gz", None, None),
    (X, "compressed", "bunny.mp4", "Big Buck Bunny", "https://test-videos.co.uk/vids/bigbuckbunny/mp4/h264/360/Big_Buck_Bunny_360_10s_1MB.mp4", None, None),
    (X, "compressed", "sound.flac", "FLAC test files", github("ietf-wg-cellar/flac-test-files", "aa7b0c6cf32994c106ae517a08134c28a96ff5b2") + "subset/01%20-%20blocksize%204096.flac", None, None),
    (X, "compressed", "gallery-1.webp", "WebP gallery", "https://www.gstatic.com/webp/gallery/1.webp", None, None),

    # a large photo, one from an early digital camera (TIFF) and one from an oblique angle (BMP), a page photographed in grey,
    # drawn comics scanned in grey (TIFF, in tiles), a plot with an alpha channel, a satellite's picture (TIFF),
    # ultrasound (DICOM), and a telescope's 32-bit floats (FITS)
    (X, "image", "flower.ppm", "libjxl test data", github("libjxl/testdata", "73695d303670c90e4d506ea89d9901b081385089") + "jxl/flower/flower.png", "png", (0, 6 * M)),
    (X, "image", "camera.tif", "libtiff pictures", LIBTIFF, "tar:libtiffpic/pc260001.tif", None),
    (X, "image", "cramps.tif", "libtiff pictures", LIBTIFF, "tar:libtiffpic/cramps-tile.tif", None),
    (X, "image", "graffiti.bmp", "OpenCV samples", OPENCV + "graf1.png", "png:bmp", None),
    (X, "image", "sudoku.pgm", "OpenCV samples", OPENCV + "sudoku.png", "png:grey", None),
    (X, "image", "bars.pam", "Matplotlib tests", github("matplotlib/matplotlib", "bcf18b1b9ed6f6dc1b52585e013e15b7f0f75f60")
     + "lib/mpl_toolkits/mplot3d/tests/baseline_images/test_axes3d/bar3d.png", "png", None),
    (X, "image", "landsat.tif", "Rasterio tests", github("rasterio/rasterio", "77cdb4a893fe3ced6ea2f3400d371c80ec0e18f2") + "tests/data/RGB.byte.tif", None, None),
    (X, "image", "ultrasound.dcm", "pydicom data", github("pydicom/pydicom-data", "abc42b90985fb6cf385aa4af766d2c9c94a257a4") + "data_store/data/US1_UNCR.dcm", None, None),
    (X, "image", "hubble-foc.fits", "NASA FITS samples", "https://fits.gsfc.nasa.gov/samples/FOCx38i0101t_c0f.fits", None, None),

    (X, "genomic", "human-chr22.fa", "nf-core test data", NFCORE + "genome/GRCh37_chr22.fasta.gz", "gunzip", (20 * M, 4 * M)),
    (X, "genomic", "proteins.fa", "EMBL-EBI", EBI + "gencode/Gencode_human/release_44/gencode.v44.pc_translations.fa.gz", "gunzip", (0, 3 * M)),
    (X, "genomic", "rfam.sto", "EMBL-EBI", EBI + "Rfam/14.9/Rfam.seed.gz", "gunzip", (10 * M, 4 * M)),
    (X, "genomic", "1aon.pdb", "RCSB PDB", "https://files.rcsb.org/download/1AON.pdb", None, None),
    (X, "genomic", "mitochondrion.fa", "minimap2", github("lh3/minimap2", "9bbf994c25831ff695311eef91ea9c4f73dff214") + "test/MT-human.fa", None, None),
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
    if how.startswith("png"):
        return raster(data, how[4:])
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


def raster(data, form):
    """An 8-bit PNG of RGB or RGBA, not interlaced, without its compression: as PPM, or PAM if it has an alpha
    channel; as `bmp`; or its green as PGM, for pictures in grey (`grey`)."""
    at, idat = 8, b""
    while at < len(data):
        size, kind = struct.unpack(">I4s", data[at:at + 8])
        body = data[at + 8:at + 8 + size]
        if kind == b"IHDR":
            width, height, depth, colour, _, _, interlaced = struct.unpack(">IIBBBBB", body)
            assert depth == 8 and colour in (2, 6) and interlaced == 0
        elif kind == b"IDAT":
            idat += body
        at += size + 12
    each = 3 if colour == 2 else 4
    raw, stride = zlib.decompress(idat), each * width
    above, out = bytes(stride), []
    for y in range(height):
        row = y * (stride + 1)
        method, line = raw[row], bytearray(raw[row + 1:row + 1 + stride])
        for i in range(stride):
            a = line[i - each] if i >= each else 0
            b, c = above[i], above[i - each] if i >= each else 0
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
    if form == "grey":
        return b"P5\n%d %d\n255\n" % (width, height) + b"".join(row[1::each] for row in out)
    if form == "bmp":
        assert each == 3
        rows = []
        for row in reversed(out):
            line = bytearray(row)
            line[0::3], line[2::3] = row[2::3], row[0::3]
            rows.append(bytes(line) + bytes(-stride % 4))
        pixels = b"".join(rows)
        return struct.pack("<2sIIIIiiHHIIiiII", b"BM", 54 + len(pixels), 0, 54, 40, width, height, 1, 24, 0, len(pixels), 2835, 2835, 0, 0) + pixels
    if each == 4:
        return b"P7\nWIDTH %d\nHEIGHT %d\nDEPTH 4\nMAXVAL 255\nTUPLTYPE RGB_ALPHA\nENDHDR\n" % (width, height) + b"".join(out)
    return b"P6\n%d %d\n255\n" % (width, height) + b"".join(out)


def one_set_each():
    """No source or URL is in two sets."""
    seen = {}
    for group, _, _, source, url, _, _ in FILES:
        for key in (source, url):
            if seen.setdefault(key, group) != group:
                sys.exit(f"{key} is in two sets")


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


def compare(corpus, manifest):
    """For each file of `validation3`, the share of its pieces of 24 bytes that a file of another set has
    too, beside the file with the most. Pieces of fewer than 6 different bytes don't count. One in
    64 is looked at, chosen by its own bytes, so both sides choose the same ones."""
    size = 24

    def pieces(data):
        out, last = set(), len(data) - size
        for at in range(last + 1):
            if (int.from_bytes(data[at:at + 4], "little") * 2654435761 & 0xffffffff) < 1 << 26:
                piece = data[at:at + size]
                if len(set(piece)) >= 6:
                    out.add(piece)
        return out

    def of(f):
        with open(os.path.join(corpus.to, f["set"], f["kind"], f["name"]), "rb") as g:
            return pieces(g.read())

    others = [(f, of(f)) for f in manifest if f["set"] != X]
    for f in manifest:
        if f["set"] == X:
            mine = of(f)
            shared, name = max((len(mine & theirs), f"{g['set']}/{g['kind']}/{g['name']}") for g, theirs in others)
            print(f"{100 * shared / max(len(mine), 1):5.1f}% of {len(mine):6}  {f['kind']}/{f['name']}: {name if shared else '-'}")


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
    parser.add_argument("--compare", action="store_true", help="also compare the files of validation3 with the others")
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
        manifest = build(corpus)
        show(manifest)
        if args.compare:
            compare(corpus, manifest)
    finally:
        if args.pin:
            corpus.save_lock()


if __name__ == "__main__":
    main()
