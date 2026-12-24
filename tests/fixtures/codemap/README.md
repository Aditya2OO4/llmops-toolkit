Small projects the code map scanner reads in tests (tests/test_codemap_scan.py). They are never
imported or run: some import libraries that are not installed, `syntax_error/broken.py` does not
parse, and `import_marker/evil.py` writes a file if it is ever imported (it must not be).
