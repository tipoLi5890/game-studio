# targets: unreal-config-logs/scripts/log_scan.py, unreal-editor-python/scripts/editor_run.py, unreal-automation-tests/scripts/test_report.py, unreal-packaging/scripts/uat_run.py
import re as _unreal_re

# The engine documents its log categories and verbosity names, and the automation framework's
# result lines; it does not document the whole line layout, so a line counts when a category
# token is followed by a verbosity word, wherever the line's prefix ends. Heuristic by design.
UNREAL_LOG_LEVEL = _unreal_re.compile(
    r'(?:^|[\s\]])(?P<category>[A-Za-z][A-Za-z0-9_]*):\s+(?P<verbosity>Fatal|Error|Warning):\s')
UNREAL_TEST_DONE = _unreal_re.compile(
    r'Test Completed\. Result=\{(?P<result>[^}]*)\}\.?\s*Name=\{(?P<name>[^}]*)\}\s*Path=\{(?P<path>[^}]*)\}')
UNREAL_TESTS_EXIT = _unreal_re.compile(r'\*{4} TEST COMPLETE\. EXIT CODE: (?P<code>-?\d+) \*{4}')
UNREAL_DEV_SENTINEL = _unreal_re.compile(r'\bUNREAL_DEV_(?P<state>DONE|FAIL)\b\s*(?P<rest>.*)$')


def unreal_log_markers(text):
    """The marker lines of an engine log or captured stdout, as a dict of lists:
    'fatal', 'error', 'warning': (line number, category, line); 'tests': (line number, result,
    name, path); 'tests_exit': (line number, code); 'sentinel': (line number, 'DONE' or 'FAIL',
    rest of the line). ANSI colour codes are stripped first."""
    found = {'fatal': [], 'error': [], 'warning': [], 'tests': [], 'tests_exit': [], 'sentinel': []}
    for no, raw in enumerate(text.splitlines(), 1):
        line = _unreal_re.sub(r'\x1b\[[0-9;]*m', '', raw).rstrip()
        m = UNREAL_LOG_LEVEL.search(line)
        if m:
            found[m.group('verbosity').lower()].append((no, m.group('category'), line))
        m = UNREAL_TEST_DONE.search(line)
        if m:
            found['tests'].append((no, m.group('result'), m.group('name'), m.group('path')))
        m = UNREAL_TESTS_EXIT.search(line)
        if m:
            found['tests_exit'].append((no, int(m.group('code'))))
        m = UNREAL_DEV_SENTINEL.search(line)
        if m:
            found['sentinel'].append((no, m.group('state'), m.group('rest').strip()))
    return found
