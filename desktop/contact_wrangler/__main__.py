"""Start the app window, or run from the command line:

    python -m contact_wrangler                      # opens the window
    python -m contact_wrangler icloud.vcf google.vcf --out results
"""
import argparse
import sys

from . import core, pipeline


def cli(argv):
    ap = argparse.ArgumentParser(prog="contact_wrangler", description="Merge and clean exported contact files.")
    ap.add_argument("files", nargs="+", help=".vcf files or folders")
    ap.add_argument("--out", default="contact-wrangler-results", help="folder for the results")
    ap.add_argument("--region", default="US", help="default country code for phone numbers, e.g. US, GB")
    ap.add_argument("--national", action="store_true", help="write numbers without +country code")
    ap.add_argument("--no-download", action="store_true", help="don't download linked photos")
    ap.add_argument("--keep-case", action="store_true", help="don't fix ALL CAPS names")
    ap.add_argument("--no-name-merge", action="store_true", help="don't merge on identical names alone")
    ap.add_argument("--keep-empty", action="store_true", help="keep contacts with no phone/email/address")
    a = ap.parse_args(argv)
    opts = core.Options(region=a.region.upper(), phone_style="national" if a.national else "international",
                        fix_case=not a.keep_case, merge_same_name=not a.no_name_merge, separate_empty=not a.keep_empty)
    res = pipeline.run(a.files, a.out, opts, download_photos=not a.no_download)
    print(f"Report: {res['report']}")


def main():
    import os
    if sys.stdout is None:  # windowed .exe has no console
        sys.stdout = open(os.devnull, "w")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w")
    for stream in (sys.stdout, sys.stderr):  # Windows consoles default to cp1252, which can't print "→"
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    if len(sys.argv) > 1:
        cli(sys.argv[1:])
    else:
        from .gui import main as gui_main
        gui_main()


if __name__ == "__main__":
    main()
