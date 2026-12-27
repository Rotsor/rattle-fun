#!/usr/bin/env python3
"""Fetches the files that `tune.py` measures on, as `../TUNING.md` describes them.

Usage, from crates/:

    python3 -I zstd/tests/corpus.py            # fetch what is missing, check everything
    python3 -I zstd/tests/corpus.py --list     # the corpus by set and kind, from the manifest
    python3 -I zstd/tests/corpus.py --final    # THE TEST SET. Once, after the design is frozen

    python3 -I zstd/tests/corpus.py --compare  # how much each file of validation5 shares with the other sets

The files go to `rattle-fun/corpus/` (`--to`): `downloads/` as they came, `development/KIND/NAME`,
`validation/KIND/NAME`, `validation2/KIND/NAME`, `validation3/KIND/NAME`, `validation4/KIND/NAME`,
`validation5/KIND/NAME`, and `manifest.json` with each
file's kind, set, source, size and SHA-256. Since phase 9 of TUNING.md, `validation` is the second half of
the development files, under its old name. `validation2` was the validation set of phases 9 and 10, and
`validation3` is the one of the retest after them. `validation4` was for the first look after the
final test (phases 11 and 12), and `validation5` is sealed for a look after it. Since 2026-12-25
development has two kinds more, `table` and `large`, all of whose files are new:
`tune.py NAME --kinds` with the thirteen of `OLD_KINDS` leaves them out, and with `--half 1` too
it takes just the files that `--half 1` took before.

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
IRS = "https://www.irs.gov/pub/irs-soi/"
NCES = "https://nces.ed.gov/programs/digest/d15/tables/xls/"
EIA861 = "https://www.eia.gov/electricity/data/eia861/archive/zip/f86110.zip"
GLOBALVOICES = "https://object.pouta.csc.fi/OPUS-GlobalVoices/v2018q4/moses/"
NGINX = "https://nginx.org/download/nginx-1.24.0.tar.gz"
RDATASETS = github("vincentarelbundock/Rdatasets", "1dcc2bf5f955cc1224a3e1307256e1fe86b68dae") + "csv/"
GDP = github("datasets/gdp", "f25fd68097e2e0e7503b4395e1a3d459f3835320") + "data/"
LNAV = github("tstack/lnav", "f323ad4a3a20af800dec7e84d3a27d627bb14c10") + "test/"
SQLITE_DOCS = "https://www.sqlite.org/2023/sqlite-doc-3440200.zip"
JAVADOC = "https://repo1.maven.org/maven2/org/apache/commons/commons-lang3/3.14.0/commons-lang3-3.14.0-javadoc.jar"
EPUB3 = github("IDPF/epub3-samples", "7651e2002b631e6577fadf7e9e0692fa6efb8746") + "30/"
SKIA = "https://api.nuget.org/v3-flatcontainer/skiasharp.nativeassets.win32/2.88.6/skiasharp.nativeassets.win32.2.88.6.nupkg"
JACKCESS = github("jahlborn/jackcess", "be0a2139b087a227d14cafd4ea231306a5a3a862") + "src/test/data/"
TRIMESH = github("mikedh/trimesh", "87548dfe8c31cc4d084ebb75873c43290f2bddf4") + "models/"
PILLOW = github("python-pillow/Pillow", "40b3f6af4269472d6b18b181d7c5d6b9848951ed") + "Tests/images/"
ZIKA = github("nextstrain/zika-tutorial", "4d8c89e325658173fed12d440dfbbe9a99b0ccb2")
FLYBASE = "https://s3ftp.flybase.org/releases/FB2023_05/dmel_r6.54/"
INFOPANKKI = "https://object.pouta.csc.fi/OPUS-infopankki/v1/moses/en-ru.txt.zip"
TOMCAT = "https://archive.apache.org/dist/tomcat/tomcat-9/v9.0.83/src/apache-tomcat-9.0.83-src.tar.gz"
OPSD = "https://data.open-power-system-data.org/"
FILEBEAT = github("elastic/beats", "ab58bbdce1c3be824abf461c1898d50c52918fce") + "filebeat/module/"
MTOOLS = github("rueckstiess/mtools", "154cf304349643edf2dfa0d5c816cbb21ec57b08") + "mtools/test/logfiles/"
LIBGIT2 = "https://api.nuget.org/v3-flatcontainer/libgit2sharp.nativebinaries/2.0.320/libgit2sharp.nativebinaries.2.0.320.nupkg"
OBSPY = github("obspy/obspy", "9079f60ba41869db6b497561047cf3b4530e13c1") + "obspy/"
POI = github("apache/poi", "4d758475a9c63935eebb7f3bc45cb5fa44441f52") + "test-data/spreadsheet/"
ASSIMP = github("assimp/assimp", "b4af70c194cb7a8d35a3f32e8fe464c28e9a6809") + "test/models/"
VIPS = github("libvips/libvips", "e5f525ece33bbb5fc17f7d8f45ae2a032281e5e8") + "test/test-suite/images/"
TOMATO = "https://solgenomics.net/ftp/tomato_genome/annotation/ITAG4.0_release/"
BIOPERL = github("bioperl/bioperl-live", "fe498c9435200b41d6cfe3b61f2fccdfec5ce002") + "t/data/"
GODOT = github("godotengine/godot-docs", "a272665d44635ec24da0d73835198b3273c58053")

K, M = 1000, 1000 * 1000
D, V, W, X, Y, Z = "development", "validation", "validation2", "validation3", "validation4", "validation5"

# Development's kinds before 2026-12-25: `tune.py NAME --kinds` with these gives scores to compare with older ones, as `--list` says
OLD_KINDS = "arm64,compressed,csv,database,genomic,image,json,logs,markup,numeric,prose,source,x86"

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

    # ---- development's additions of 2026-12-25, for causes that none of its files showed: tables of cells or structs of a
    # fixed width, and files of more than 8 MB. They are the only ones of these two kinds in development, so that a score
    # without them is one of the other thirteen (`OLD_KINDS`)
    (D, "table", "migration-texas.xls", "IRS", IRS + "county0910.zip", "zip:co0910iTX.xls", None),
    (D, "table", "income-by-state.xls", "IRS", IRS + "08in54cm.xls", None, None),
    (D, "table", "country-risk.xls", "Damodaran", "https://pages.stern.nyu.edu/~adamodar/pc/archives/ctryprem15.xls", None, None),
    (D, "table", "zipcodes.sas7bdat", "IRS", IRS + "zipcode08.zip", "zip:zipcode08.sas7bdat", (0, 6 * M)),
    (D, "table", "flight.ulg", "PX4", github("PX4/pyulog", "07efc5ba91eea280fa48b6f8a061c9512c7b5c2b") + "test/sample.ulg", None, None),
    (D, "large", "freedoom2.wad", "Freedoom", "https://github.com/freedoom/freedoom/releases/download/v0.12.1/freedoom-0.12.1.zip",
     "zip:freedoom-0.12.1/freedoom2.wad", None),
    (D, "large", "glibc.tar", "glibc", "https://ftp.gnu.org/gnu/glibc/glibc-2.38.tar.gz", "gunzip", (0, 32 * M)),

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

    # ---- validation4, for the first look after the final test: the same kinds and development's two new ones, from other sources again.
    # 36 of its 78 files are under 256 KB, and each kind but `large` has some
    (Y, "prose", "globalvoices.ar.txt", "Global Voices (OPUS)", GLOBALVOICES + "ar-en.txt.zip", "zip:GlobalVoices.ar-en.ar", (0, 4 * M)),
    (Y, "prose", "globalvoices.150k.sw.txt", "Global Voices (OPUS)", GLOBALVOICES + "en-sw.txt.zip", "zip:GlobalVoices.en-sw.sw", (1 * M, 150 * K)),
    (Y, "prose", "command-line.zh.md", "The Art of Command Line", github("jlevy/the-art-of-command-line", "6b50745d2e788add2e8f1ed29010e72659a9a074") + "README-zh.md", None, None),
    (Y, "prose", "lifetimes.md", "The Rust book", github("rust-lang/book", "0dc9b6b273e51160f839868c1b8287a4e4221cec") + "src/ch10-03-lifetime-syntax.md", None, None),

    (Y, "source", "nginx.tar", "nginx", NGINX, "gunzip", (0, 6 * M)),
    (Y, "source", "vue.js", "Vue", "https://cdn.jsdelivr.net/npm/vue@3.3.9/dist/vue.global.js", None, None),
    (Y, "source", "lodash.min.js", "Lodash", "https://cdn.jsdelivr.net/npm/lodash@4.17.21/lodash.min.js", None, None),
    (Y, "source", "sort.jl", "Julia", "https://raw.githubusercontent.com/JuliaLang/julia/v1.10.0/base/sort.jl", None, None),
    (Y, "source", "models.py", "Requests", github("psf/requests", "76dfda3dbbe33933fa68700320ad889a3b97aa6a") + "src/requests/models.py", None, None),

    (Y, "json", "stripe.json", "Stripe OpenAPI", github("stripe/openapi", "2b75040c793dde22a3382eed6054a4bdbcf6e028") + "openapi/spec3.json", None, (0, 4 * M)),
    (Y, "json", "package-lock.json", "npm", github("npm/cli", "7acc37758c66bd6c7fb04d80e21b61c2e886a71a") + "package-lock.json", None, None),
    (Y, "json", "pivot-tables.ipynb", "Python Data Science Handbook", github("jakevdp/PythonDataScienceHandbook", "d66231454ef753818dc9213c9b5942e067266966")
     + "notebooks/03.09-Pivot-Tables.ipynb", None, None),
    (Y, "json", "wikidata-p633.json", "OpenRefine tests", github("OpenRefine/OpenRefine", "4805d807847a43a0d4b5304fd4b3701cb83ce416")
     + "extensions/wikibase/tests/data/entitycache/entitycache-P633.json", None, None),

    (Y, "csv", "drought.csv", "TidyTuesday", github("rfordatascience/tidytuesday", "8383fa7db0259757228a67dbe7847a4df3fc64ad") + "data/2022/2022-06-14/drought.csv", None, (0, 4 * M)),
    (Y, "csv", "gdp.csv", "Datasets: GDP", GDP + "gdp.csv", None, None),
    (Y, "csv", "houses.csv", "Rdatasets", RDATASETS + "ggplot2/txhousing.csv", None, None),
    (Y, "csv", "quarrels.csv", "Rdatasets", RDATASETS + "HistData/Quarrels.csv", None, None),
    (Y, "csv", "top-economies.csv", "Datasets: GDP", GDP + "top-economies.csv", None, None),

    # events of Windows, as JSON and in their own binary format, both from machines set up for this
    (Y, "logs", "sysmon.json", "OTRF Security Datasets", github("OTRF/Security-Datasets", "d9d40ef123d2c87d5d3df28c96bcab4f0faccc87")
     + "datasets/atomic/windows/lateral_movement/host/empire_shell_dcerpc_smb_service_dll_hijack.zip",
     "zip:empire_shell_dcerpc_smb_service_dll_hijack_2020-09-21232839.json", (0, 4 * M)),
    (Y, "logs", "sysmon.evtx", "EVTX attack samples", github("sbousseaden/EVTX-ATTACK-SAMPLES", "4ceed2f4706daf601c212a8f91c113dd85349a2c")
     + "AutomatedTestingTools/PanacheSysmon_vs_AtomicRedTeam01.evtx", None, None),
    (Y, "logs", "build-gsl.log", "Debian build logs", "https://buildd.debian.org/status/fetch.php?pkg=gsl&arch=arm64&ver=2.8%2Bdfsg-5&stamp=1730830858&raw=1", None, None),
    (Y, "logs", "dmesg.log", "lnav", LNAV + "logfile_dmesg.0", None, None),
    (Y, "logs", "xorg.log", "lnav", LNAV + "Xorg.log.0", None, None),

    (Y, "markup", "linear-algebra.xhtml", "EPUB 3 samples", EPUB3 + "linear-algebra/EPUB/xhtml/fcla-xml-2.30li58.xhtml", None, None),
    (Y, "markup", "string-utils.html", "Apache Commons Lang", JAVADOC, "zip:org/apache/commons/lang3/StringUtils.html", None),
    (Y, "markup", "lang-createtable.html", "SQLite documentation", SQLITE_DOCS, "zip:sqlite-doc-3440200/lang_createtable.html", None),
    (Y, "markup", "lang-vacuum.html", "SQLite documentation", SQLITE_DOCS, "zip:sqlite-doc-3440200/lang_vacuum.html", None),
    (Y, "markup", "char-utils.html", "Apache Commons Lang", JAVADOC, "zip:org/apache/commons/lang3/CharUtils.html", None),

    (Y, "x86", "emacs", "Debian emacs", DEBIAN + "e/emacs/emacs-nox_28.2+1-15_amd64.deb", "deb:./usr/bin/emacs-nox", (0, 5 * M)),
    (Y, "x86", "skia.dll", "SkiaSharp", SKIA, "zip:runtimes/win-x86/native/libSkiaSharp.dll", (0, 4 * M)),
    (Y, "x86", "make", "Debian make", DEBIAN + "m/make-dfsg/make_4.3-4.1_amd64.deb", "deb:./usr/bin/make", None),
    (Y, "x86", "gzip", "Debian gzip", DEBIAN + "g/gzip/gzip_1.12-1_amd64.deb", "deb:./bin/gzip", None),
    (Y, "x86", "time", "Debian time", DEBIAN + "t/time/time_1.9-0.2_amd64.deb", "deb:./usr/bin/time", None),

    # arm64, but 32-bit ARM's cpio and MIPS's screen
    (Y, "arm64", "mariadbd.arm64", "Debian mariadb", DEBIAN + "m/mariadb/mariadb-server-core_10.11.4-1~deb12u1_arm64.deb", "deb:./usr/sbin/mariadbd", (0, 5 * M)),
    (Y, "arm64", "wget.arm64", "Debian wget", DEBIAN + "w/wget/wget_1.21.3-1+b1_arm64.deb", "deb:./usr/bin/wget", None),
    (Y, "arm64", "screen.mips64el", "Debian screen", DEBIAN + "s/screen/screen_4.9.0-4_mips64el.deb", "deb:./usr/bin/screen", None),
    (Y, "arm64", "patch.arm64", "Debian patch", DEBIAN + "p/patch/patch_2.7.6-7_arm64.deb", "deb:./usr/bin/patch", None),
    (Y, "arm64", "cpio.armhf", "Debian cpio", DEBIAN + "c/cpio/cpio_2.13+dfsg-7.1_armhf.deb", "deb:./bin/cpio", None),
    (Y, "arm64", "bc.arm64", "Debian bc", DEBIAN + "b/bc/bc_1.07.1-3_arm64.deb", "deb:./usr/bin/bc", None),

    (Y, "database", "murder-mystery.sqlite", "SQL Murder Mystery", github("NUKnightLab/sql-mysteries", "a7aa22701bd41b24e905be387fb17326db982df9") + "sql-murder-mystery.db", None, None),
    (Y, "database", "index-codes.mdb", "Jackcess tests", JACKCESS + "V1997/testIndexCodesV1997.mdb", None, None),
    (Y, "database", "spatialite.sqlite", "Datasette tests", github("simonw/datasette", "fa8ff0888421c6a68da33ac223072d0afbbc7462") + "tests/spatialite.db", None, None),
    (Y, "database", "test2.mdb", "Jackcess tests", JACKCESS + "V1997/test2V1997.mdb", None, None),
    (Y, "database", "dictionary.rdb", "redis-rdb-tools", github("sripathikrishnan/redis-rdb-tools", "548b11ec3c81a603f5b321228d07a61a0b940159") + "tests/dumps/dictionary.rdb", None, None),

    # weights as 32-bit floats and in a file for llama.cpp, seismic traces in IBM's floats, 16-bit speech
    (Y, "numeric", "whisper.float32", "Whisper", HF + "openai/whisper-tiny/resolve/169d4a4341b33bc18d8881c4b69c2e104e1cc0af/model.safetensors", None, (60 * M, 3 * M)),
    (Y, "numeric", "stories260k.gguf", "TinyLlamas", HF + "ggml-org/models/resolve/499bc8821c6b12b4e53c5bffcb21ec206f212d81/tinyllamas/stories260K.gguf", None, None),
    (Y, "numeric", "traces.sgy", "segyio", github("equinor/segyio", "4b914fffeb11905953ab5ad9c989152dd2e1ee6f") + "test-data/multiformats/Format1msb.sgy", None, None),
    (Y, "numeric", "speech.wav", "CMU ARCTIC", "http://www.festvox.org/cmu_arctic/cmu_arctic/cmu_us_bdl_arctic/wav/arctic_a0001.wav", None, None),

    # BIFF, a catalogue of stars (32 bytes each), triangles (50 bytes each), captured packets
    (Y, "table", "utilities.xls", "EIA", EIA861, "zip:file4_2010.xls", None),
    (Y, "table", "demand.xls", "EIA", EIA861, "zip:file3_2010.xls", None),
    (Y, "table", "utilities-6.xls", "EIA", EIA861, "zip:file6_2010.xls", None),
    (Y, "table", "colleges.xls", "NCES", NCES + "tabn302.60.xls", None, None),
    (Y, "table", "enrollment.xls", "NCES", NCES + "tabn203.20.xls", None, None),
    (Y, "table", "bright-stars.bin", "Harvard star catalogues", "http://tdc-www.harvard.edu/catalogs/BSC5", None, None),
    (Y, "table", "counter.stl", "trimesh", TRIMESH + "counter.unitsmm.STL", None, None),
    (Y, "table", "plate.stl", "trimesh", TRIMESH + "plate_holes.STL", None, None),
    (Y, "table", "arp.pcap", "tcpdump", github("the-tcpdump-group/tcpdump", "e78fd37cfe9da91ddf48a634e98f8a6e82f7d7f3") + "tests/arp-oobr.pcap", None, None),

    (Y, "compressed", "nginx.tar.gz", "nginx", NGINX, None, None),
    (Y, "compressed", "soundtrack.mp3", "EPUB 3 samples", EPUB3 + "cc-shared-culture/EPUB/audio/asharedculture_soundtrack.mp3", None, (0, 1 * M)),
    (Y, "compressed", "junit.jar", "JUnit", "https://repo1.maven.org/maven2/org/junit/jupiter/junit-jupiter-api/5.10.1/junit-jupiter-api-5.10.1.jar", None, None),
    (Y, "compressed", "icons.woff2", "Bootstrap Icons", "https://cdn.jsdelivr.net/npm/bootstrap-icons@1.11.2/font/fonts/bootstrap-icons.woff2", None, None),

    # clothes in grey, a template of brains (NIfTI), bacteria (TIFF), and Pillow's test pictures
    (Y, "image", "fashion.idx", "Fashion-MNIST", github("zalandoresearch/fashion-mnist", "b2617bb6d3ffa2e429640350f613e3291e10b141") + "data/fashion/t10k-images-idx3-ubyte.gz", "gunzip", (0, 2 * M)),
    (Y, "image", "mni152.nii", "NiiVue images", github("neurolabusc/niivue-images", "87579783591ae33603452ba48f1e20cc80a860f6") + "mni152.nii.gz", "gunzip", (0, 4 * M)),
    (Y, "image", "bacteria.tif", "imageio", github("imageio/imageio-binaries", "f8f64710ea88e7e4a352c0f7d8c0deac9f5fd685") + "images/bacterial_colony.tif", None, None),
    (Y, "image", "tv16.sgi", "Pillow tests", PILLOW + "tv16.sgi", None, None),
    (Y, "image", "hopper.bmp", "Pillow tests", PILLOW + "hopper.bmp", None, None),

    (Y, "genomic", "fly.gtf", "FlyBase", FLYBASE + "gtf/dmel-all-r6.54.gtf.gz", "gunzip", (0, 4 * M)),
    (Y, "genomic", "zika.fa", "Nextstrain", ZIKA + "data/sequences.fasta", None, None),
    (Y, "genomic", "kinase.hmm", "HMMER", github("EddyRivasLab/hmmer", "9acd8b6758a0ca5d21db6d167e0277484341929b") + "tutorial/Pkinase.hmm", None, None),
    (Y, "genomic", "transcript.gff", "BCFtools", github("samtools/bcftools", "f4795bde7672b958f30228061de0ce23a916b1f6") + "test/csq/ENST00000000000/ENST00000000000.gff", None, None),
    (Y, "genomic", "zika.gb", "Nextstrain", ZIKA + "config/zika_outgroup.gb", None, None),

    # 8 to 64 MB: XML, a library of C++, source, a table of stars, a genome, the orbits of planets (64-bit floats), and an index for
    # full-text search
    (Y, "large", "unicode.xml", "Unicode Character Database", "https://www.unicode.org/Public/15.1.0/ucdxml/ucd.nounihan.flat.zip", "zip:ucd.nounihan.flat.xml", None),
    (Y, "large", "libwebkit2gtk.so", "Debian webkit2gtk", DEBIAN + "w/webkit2gtk/libwebkit2gtk-4.0-37_2.42.2-1~deb12u1_amd64.deb",
     "deb:./usr/lib/x86_64-linux-gnu/libwebkit2gtk-4.0.so.37.67.5", (0, 40 * M)),
    (Y, "large", "ruby.tar", "Ruby", "https://cache.ruby-lang.org/pub/ruby/3.2/ruby-3.2.2.tar.gz", "gunzip", (0, 32 * M)),
    (Y, "large", "stars.csv", "HYG database", github("astronexus/HYG-Database", "c7f7f883fe678cc7680169a50ccd7dcc49b060ce") + "hyg/CURRENT/hygdata_v41.csv", None, None),
    (Y, "large", "fly.fa", "FlyBase", FLYBASE + "fasta/dmel-all-chromosome-r6.54.fasta.gz", "gunzip", (0, 16 * M)),
    (Y, "large", "planets.bsp", "JPL NAIF", "https://naif.jpl.nasa.gov/pub/naif/generic_kernels/spk/planets/de432s.bsp", None, None),
    (Y, "large", "search.sqlite", "SQLite documentation", SQLITE_DOCS, "zip:sqlite-doc-3440200/search.d/search.db", None),

    # ---- validation5, sealed, for a look after validation4's: the same fifteen kinds, from other sources again
    (Z, "prose", "infopankki.ru.txt", "Infopankki (OPUS)", INFOPANKKI, "zip:infopankki.en-ru.ru", (0, 4 * M)),
    (Z, "prose", "medicines.150k.el.txt", "EMEA (OPUS)", "https://object.pouta.csc.fi/OPUS-EMEA/v3/moses/el-en.txt.zip", "zip:EMEA.el-en.el", (60 * M, 150 * K)),
    (Z, "prose", "commonmark-spec.txt", "CommonMark", github("commonmark/commonmark-spec", "8a5f7646e9f67c3004f023d262b3e6b596afc2ed") + "spec.txt", None, None),
    (Z, "prose", "containers.md", "The Turing Way", github("the-turing-way/the-turing-way", "abfcc286b9b66694695a81002b88ae1a7b574f39")
     + "book/website/reproducible-research/renv/renv-containers.md", None, None),

    # Java, OCaml, Zig, JavaScript without its spaces, Clojure
    (Z, "source", "tomcat.tar", "Apache Tomcat", TOMCAT, "gunzip", (12 * M, 6 * M)),
    (Z, "source", "echarts.min.js", "Apache ECharts", "https://cdn.jsdelivr.net/npm/echarts@5.4.3/dist/echarts.min.js", None, None),
    (Z, "source", "typecore.ml", "OCaml", github("ocaml/ocaml", "5717a14d0e3dc2b0e41ab94b82977d5761f70ea2") + "typing/typecore.ml", None, None),
    (Z, "source", "array-list.zig", "Zig", github("ziglang/zig", "67709b638224ac03820226c6744d8b6ead59184c") + "lib/std/array_list.zig", None, None),
    (Z, "source", "set.clj", "Clojure", github("clojure/clojure", "ce55092f2b2f5481d25cff6205470c1335760ef6") + "src/clj/clojure/set.clj", None, None),

    (Z, "json", "compute-api.json", "Google API client for Go", github("googleapis/google-api-go-client", "e0f566e061fdf8ff5063e01b4aee31e142d91ab1")
     + "compute/v1/compute-api.json", None, (0, 4 * M)),
    (Z, "json", "node-exporter.json", "rfmoz/grafana-dashboards", github("rfmoz/grafana-dashboards", "379822b9c49a10a3d42c3eec5ed8e6b24271c7bc")
     + "prometheus/node-exporter-full.json", None, None),
    (Z, "json", "elements.json", "Periodic Table JSON", github("Bowserinator/Periodic-Table-JSON", "a4859536499c2cb7ddf2666d8273e4ec98084d0a") + "PeriodicTableJSON.json", None, None),
    (Z, "json", "animation.json", "Lottie", github("airbnb/lottie-web", "bede03d25d232826e0c9dca1733d542d8a7754fb") + "demo/adrock/data.json", None, None),
    (Z, "json", "messages.hi.json", "Mastodon", github("mastodon/mastodon", "aa681189f3ef03f319cdb8674c3bdb623f6da4f1") + "app/javascript/mastodon/locales/hi.json", None, None),

    (Z, "csv", "runways.csv", "OurAirports", github("davidmegginson/ourairports-data", "0923161ce2b82aa6eb3f6342c404ecd1ea5d0874") + "runways.csv", None, (0, 4 * M)),
    (Z, "csv", "power-plants.csv", "Open Power System Data", OPSD + "conventional_power_plants/2020-10-01/conventional_power_plants_EU.csv", None, None),
    (Z, "csv", "gapminder.tsv", "Gapminder", github("jennybc/gapminder", "391b5a40d3574c3b89d889dd7d72f7f3fdb4a70c") + "inst/extdata/gapminder.tsv", None, None),
    (Z, "csv", "penguins.csv", "Palmer penguins", github("allisonhorst/palmerpenguins", "8957207b78d6ccd1b4654a9dd9c9041b657478ab") + "inst/extdata/penguins_raw.csv", None, None),
    (Z, "csv", "macrodata.csv", "statsmodels", github("statsmodels/statsmodels", "aca552d77a1f04e6b1a406140baa81d8cbe3647f") + "statsmodels/datasets/macrodata/macrodata.csv", None, None),

    (Z, "logs", "gc.log", "GCToolKit test data", github("microsoft/gctoolkit-testdata", "e46acd9470fe03f63470174f76386328cf6db836") + "gctoolkit-gclogs/streaming/gc.log", None, (0, 4 * M)),
    (Z, "logs", "redis.log", "Filebeat tests", FILEBEAT + "redis/log/test/redis-debian-1.2.6.log", None, None),
    (Z, "logs", "mongod.log", "mtools tests", MTOOLS + "mongod_4.0.10_slowdns.log", None, None),
    (Z, "logs", "mongod-shard.log", "mtools tests", MTOOLS + "sharding_360_shard.log", None, None),
    (Z, "logs", "elasticsearch.log", "Filebeat tests", FILEBEAT + "elasticsearch/server/test/test.log", None, None),

    # RDF, messages of drones, HTML made by Haddock, TeX, a flag as SVG, roff
    (Z, "markup", "schemaorg.rdf", "Schema.org", github("schemaorg/schemaorg", "c302e440e62f159efed38987b74f716de77ec078") + "data/releases/28.0/schemaorg-all-https.rdf", None, None),
    (Z, "markup", "mavlink.xml", "MAVLink", github("mavlink/mavlink", "7f40b8ce41941cd35f0b58075f7d5121e637dfb0") + "message_definitions/v1.0/common.xml", None, None),
    (Z, "markup", "data-map.html", "containers (Haskell)", "https://hackage.haskell.org/package/containers-0.6.7/docs/Data-Map-Internal.html", None, None),
    (Z, "markup", "reals.tex", "The HoTT book", github("HoTT/book", "578b85cc8d586b1677ec4335148adeb443057d24") + "reals.tex", None, None),
    (Z, "markup", "mexico.svg", "flag-icons", github("lipis/flag-icons", "a5c42303493da4afb43613011795c7910e115e0e") + "flags/4x3/mx.svg", None, None),
    (Z, "markup", "open.2", "Linux man-pages", github("mkerrisk/man-pages", "ae6b221882ce71ba82fcdbe02419a225111502f0") + "man2/open.2", None, None),

    # from GCC and, for macOS, Clang; the last one runs without a system
    (Z, "x86", "qemu", "Debian qemu", DEBIAN + "q/qemu/qemu-system-x86_7.2%2Bdfsg-7%2Bdeb12u3_amd64.deb", "deb:./usr/bin/qemu-system-x86_64", (0, 5 * M)),
    (Z, "x86", "strace", "Debian strace", DEBIAN + "s/strace/strace_6.1-0.1_amd64.deb", "deb:./usr/bin/strace", None),
    (Z, "x86", "libgit2.dylib", "LibGit2Sharp", LIBGIT2, "zip:runtimes/osx-x64/native/libgit2-e632535.dylib", None),
    (Z, "x86", "socat", "Debian socat", DEBIAN + "s/socat/socat_1.7.4.4-2_amd64.deb", "deb:./usr/bin/socat", None),
    (Z, "x86", "memtest", "Debian memtest86+", DEBIAN + "m/memtest86+/memtest86%2B_6.10-4_amd64.deb", "deb:./boot/memtest86+x64.bin", None),

    # arm64, but RISC-V's lsof and older 32-bit ARM's mawk
    (Z, "arm64", "libqt5core.so", "Debian qtbase", DEBIAN + "q/qtbase-opensource-src/libqt5core5a_5.15.8%2Bdfsg-11_arm64.deb", "deb:./usr/lib/aarch64-linux-gnu/libQt5Core.so.5.15.8", (0, 5 * M)),
    (Z, "arm64", "fish.arm64", "Debian fish", DEBIAN + "f/fish/fish_3.6.0-3.1%2Bdeb12u1_arm64.deb", "deb:./usr/bin/fish", None),
    (Z, "arm64", "tc.arm64", "Debian iproute2", DEBIAN + "i/iproute2/iproute2_6.1.0-3_arm64.deb", "deb:./sbin/tc", None),
    (Z, "arm64", "rsync.arm64", "Debian rsync", DEBIAN + "r/rsync/rsync_3.2.7-1_arm64.deb", "deb:./usr/bin/rsync", None),
    (Z, "arm64", "lsof.riscv64", "Debian lsof", DEBIAN + "l/lsof/lsof_4.95.0-1_riscv64.deb", "deb:./usr/bin/lsof", None),
    (Z, "arm64", "mawk.armel", "Debian mawk", DEBIAN + "m/mawk/mawk_1.3.4.20200120-3.1_armel.deb", "deb:./usr/bin/mawk", None),

    # SQLite, MaxMind's older format, map tiles in SQLite, dBase
    (Z, "database", "us-counties.sqlite", "Countries States Cities", github("dr5hn/countries-states-cities-database", "d324b7ad6f5021ea92f432e6112d43beedc1f5a7") + "sqlite/counties.sqlite3", None, (0, 4 * M)),
    (Z, "database", "geoip.dat", "Debian geoip-database", DEBIAN + "g/geoip-database/geoip-database_20231212-1_all.deb", "deb:./usr/share/GeoIP/GeoIP.dat", None),
    (Z, "database", "tiles.mbtiles", "node-mbtiles tests", github("mapbox/node-mbtiles", "03220bc2fade2ba197ea2bab9cc44033f3a0b37e") + "test/fixtures/plain_1.mbtiles", None, None),
    (Z, "database", "block-groups.dbf", "PyShp tests", github("GeospatialPython/pyshp", "f090bef866e7d65fa64b366bfd8dcfcc2a40aa47") + "tests/shapefiles/blockgroups.dbf", None, None),
    (Z, "database", "r-datasets.sqlite", "RSQLite", github("r-dbi/RSQLite", "285dcb4204a70f641a778f82672a8223d507e1ce") + "inst/db/datasets.sqlite", None, None),

    # weights, the movement of a protein's atoms (both 32-bit floats), 16-bit speech, and a seismogram (32-bit floats)
    (Z, "numeric", "resnet-18.float32", "ResNet-18", HF + "microsoft/resnet-18/resolve/65a5785d9156231087c481e0c7dd33a5ff6f7e3e/model.safetensors", None, (30 * M, 3 * M)),
    (Z, "numeric", "protein.dcd", "MDAnalysis tests", github("MDAnalysis/mdanalysis", "d965de9254568acf4640c3332b9c103eb7a7a49a") + "testsuite/MDAnalysisTests/data/adk_dims.dcd", None, None),
    (Z, "numeric", "jfk.wav", "whisper.cpp", github("ggerganov/whisper.cpp", "c331e9ca30b539cb5104150cabd654b6d6cd011c") + "samples/jfk.wav", None, None),
    (Z, "numeric", "tremor.sac", "ObsPy tests", OBSPY + "signal/tests/data/CRLZ.HHZ.10.NZ.SAC", None, None),

    # SAS's transport format, BIFF, triangles (50 bytes each), captured packets, a drone's log
    (Z, "table", "foods.xpt", "CDC NHANES", "https://wwwn.cdc.gov/Nchs/Data/Nhanes/Public/2015/DataFiles/DRXFCD_I.xpt", None, None),
    (Z, "table", "gases.xls", "Apache POI tests", POI + "57231_MixedGasReport.xls", None, None),
    (Z, "table", "formatting.xls", "Apache POI tests", POI + "ConditionalFormattingSamples.xls", None, None),
    (Z, "table", "printer-part.stl", "Prusa i3", github("prusa3d/Original-Prusa-i3", "529e5ad6892ce3b25015b7cca7f0481b8335a76c") + "Printed-Parts/STL/extruder-body.stl", None, None),
    (Z, "table", "wuson.stl", "Assimp tests", ASSIMP + "STL/Wuson.stl", None, None),
    (Z, "table", "nvme.pcapng", "Wireshark tests", github("wireshark/wireshark", "356db36dad7e3a7221ad0f1ea7a5b20673746e72") + "test/captures/nvme-tcp-admin.pcapng", None, None),
    (Z, "table", "drone.bin", "pymavlink", github("ArduPilot/pymavlink", "ea3d17445276e8153e086ef31f92f3275f4dc964") + "tests/test.BIN", None, None),

    (Z, "compressed", "tomcat.tar.gz", "Apache Tomcat", TOMCAT, None, (2 * M, 1 * M)),
    (Z, "compressed", "zero-trust.pdf", "NIST", "https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-207.pdf", None, None),
    (Z, "compressed", "images.docx", "python-docx tests", github("python-openxml/python-docx", "e45454602b53e8e572b179ccf1c91093ec9f4ed7") + "tests/test_files/having-images.docx", None, None),
    (Z, "compressed", "tonemap.jpg", "Godot documentation", GODOT + "tutorials/rendering/img/rendering_hdr_output_tonemap_white.jpg", None, None),
    (Z, "compressed", "font-awesome.woff2", "Font Awesome", "https://cdn.jsdelivr.net/npm/@fortawesome/fontawesome-free@6.5.1/webfonts/fa-regular-400.woff2", None, None),

    # marbles (BMP), a head by magnetic resonance (16 bits, TIFF), a nebula (16 bits, FITS), a scene of a game, and DICOM
    (Z, "image", "marbles.bmp", "libvips tests", VIPS + "MARBLES.BMP", None, None),
    (Z, "image", "head.tif", "ImageJ samples", "https://wsr.imagej.net/images/t1-head.zip", "zip:t1-head.tif", (4 * M, 4 * M)),
    (Z, "image", "horsehead.fits", "Astropy tutorials", "http://data.astropy.org/tutorials/FITS-images/HorseHead.fits", None, None),
    (Z, "image", "navmesh.ppm", "Godot documentation", GODOT + "tutorials/navigation/img/baked_navmesh.png", "png", None),
    (Z, "image", "scan.dcm", "libvips tests", VIPS + "dicom_test_image.dcm", None, None),

    (Z, "genomic", "tomato.gff", "Sol Genomics Network", TOMATO + "ITAG4.0_gene_models.gff", None, (20 * M, 4 * M)),
    (Z, "genomic", "tree-of-life.nhx", "BioPerl tests", BIOPERL + "tol-2010-02-18.nhx", None, None),
    (Z, "genomic", "reads.fastq", "Bowtie 2", github("BenLangmead/bowtie2", "f9d216d6246d0a99a053c31beaef948ecc4304c4") + "example/reads/reads_1.fq", None, None),
    (Z, "genomic", "plant-mitochondrion.gb", "BioPerl tests", BIOPERL + "NC_001284.gbk", None, None),
    (Z, "genomic", "bacterium.embl", "BioPerl tests", BIOPERL + "ECAPAH02.embl", None, None),
    (Z, "genomic", "genes.gff3", "BioPerl tests", BIOPERL + "seqfeaturedb/test.gff3", None, None),

    # 18 to 40 MB: source, machine code of C++ and Rust, a file system (ext4), JSON, a table of hours, heights of the geoid (16 bits), and genes
    (Z, "large", "r.tar", "R", "https://cran.r-project.org/src/base/R-4/R-4.3.2.tar.gz", "gunzip", (0, 32 * M)),
    (Z, "large", "libxul.so", "Debian firefox-esr", DEBIAN + "f/firefox-esr/firefox-esr_115.6.0esr-1~deb12u1_amd64.deb", "deb:./usr/lib/firefox-esr/libxul.so", (0, 40 * M)),
    (Z, "large", "openwrt.ext4", "OpenWrt", "https://downloads.openwrt.org/releases/23.05.2/targets/x86/64/openwrt-23.05.2-x86-64-generic-ext4-rootfs.img.gz", "gunzip", (0, 32 * M)),
    (Z, "large", "city-lots.json", "San Francisco city lots", github("zemirco/sf-city-lots-json", "33c27c137784a96d0fbd7f329dceda6cc7f49fa3") + "citylots.json", None, (0, 24 * M)),
    (Z, "large", "electricity.csv", "Open Power System Data", OPSD + "time_series/2020-10-06/time_series_60min_singleindex.csv", None, (40 * M, 24 * M)),
    (Z, "large", "geoid.pgm", "GeographicLib", "https://downloads.sourceforge.net/project/geographiclib/geoids-distrib/egm96-5.zip", "zip:geoids/egm96-5.pgm", None),
    (Z, "large", "tomato-genes.fa", "Sol Genomics Network", TOMATO + "ITAG4.0_CDS.fasta", None, (0, 20 * M)),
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


def compare(corpus, manifest, chosen):
    """For each file of the set `chosen`, the share of its pieces of 24 bytes that a file of another set has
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

    others = [(f, of(f)) for f in manifest if f["set"] != chosen]
    for f in manifest:
        if f["set"] == chosen:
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
    print(f"scores on development as before 2026-12-25: tune.py NAME --kinds {OLD_KINDS}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--to", default=os.path.join(WORKSPACE, "corpus"), help="the corpus's folder")
    parser.add_argument("--pin", action="store_true", help="add new downloads and files to the lock")
    parser.add_argument("--list", action="store_true", help="only print the manifest's summary")
    parser.add_argument("--compare", nargs="?", const=Z, choices=(D, V, W, X, Y, Z), metavar="SET",
                        help="also compare the files of a set (validation5) with the other sets'")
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
            compare(corpus, manifest, args.compare)
    finally:
        if args.pin:
            corpus.save_lock()


if __name__ == "__main__":
    main()
