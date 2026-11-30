# targets: unity-cli/scripts/unity_run.py, unity-play-harness/scripts/probe.py
import json as _unity_json

# The exit codes of the unity CLI 1.1 line, as `unity commands --format json` lists them under
# data.exitCodes: code -> (name, whether the CLI marks it worth retrying). There is no exit 5.
UNITY_CLI_EXIT = {
    0: ('SUCCESS', False), 1: ('ERROR', False), 2: ('BAD_ARGS', False), 3: ('AUTH_ERROR', False),
    4: ('NEEDS_CONFIG', False), 6: ('COMMAND_FAILED', False), 7: ('NETWORK_UNREACHABLE', True),
    8: ('TESTS_FAILED', False), 9: ('INSTALL_LOCKED', True), 10: ('READY_TIMEOUT', True),
    11: ('NOT_FOUND', False), 12: ('EDITOR_UNREACHABLE', True), 13: ('REMOTE_COMMAND_FAILED', False),
    14: ('TIMEOUT', True), 15: ('RUN_FAILED', False), 16: ('JOB_SUSPENDED', True),
    17: ('UNAVAILABLE', True), 18: ('AWAITING_INPUT', True), 130: ('INTERRUPTED', True),
    141: ('OUTPUT_CLOSED', False), 143: ('TERMINATED', True),
}
# Codes after which nothing ran that could be judged: not signed in, setup missing, no such
# project or Editor, nobody reading stdout. Retryable codes are in the same position.
UNITY_CLI_NO_RUN = (3, 4, 11, 141)


def unity_cli_output(text):
    """What a `unity ... --format json` stdout holds, as a dict: 'records', every JSON document
    in it in order; 'envelope', the last record shaped like the CLI's own envelope (an object with
    a boolean `success`, a `command` and an `errors` list) or None; 'value', the last record or
    None; 'noise', the lines that are not JSON. One document may span many lines (pretty-printed);
    NDJSON gives one record per line; a bare result may be a scalar. Message text is never read."""
    found = {'records': [], 'envelope': None, 'value': None, 'noise': []}
    text = (text or '').lstrip('\ufeff')
    decoder, pos, n = _unity_json.JSONDecoder(), 0, len(text)
    while pos < n:
        eol = text.find('\n', pos)
        eol = n if eol < 0 else eol + 1
        line = text[pos:eol]
        stripped = line.strip()
        start = pos + len(line) - len(line.lstrip())
        if stripped[:1] in ('{', '['):
            try:
                doc, end = decoder.raw_decode(text, start)
            except ValueError:
                end = None
            if end is not None:
                found['records'].append(doc)
                nl = text.find('\n', end)
                nl = n if nl < 0 else nl + 1
                if text[end:nl].strip():
                    found['noise'].append(text[end:nl].strip())
                pos = nl
                continue
        if stripped:
            try:
                found['records'].append(_unity_json.loads(stripped))
            except ValueError:
                found['noise'].append(stripped)
        pos = eol
    for doc in found['records']:
        if (isinstance(doc, dict) and isinstance(doc.get('success'), bool) and 'command' in doc
                and isinstance(doc.get('errors'), list)):
            found['envelope'] = doc
    if found['records']:
        found['value'] = found['records'][-1]
    return found


def unity_cli_error_code(envelope):
    """errors[0].code of an envelope, or None."""
    errors = envelope.get('errors') if isinstance(envelope, dict) else None
    if isinstance(errors, list) and errors and isinstance(errors[0], dict) and errors[0].get('code'):
        return str(errors[0]['code'])
    return None


def unity_cli_judge(exit_code, envelope=None):
    """(verdict, reason, retryable) of one CLI exit, before any evidence is weighed. PASS: exit 0
    and no envelope with success false. UNVERIFIED: no exit code at all (never started, or ended
    by a timeout), a code the CLI marks retryable, a code after which nothing ran, or a code the
    table lacks. FAIL: every other code. A PASS here still needs the evidence the caller wants."""
    if exit_code is None:
        return 'UNVERIFIED', 'the CLI gave no exit code', False
    name, retryable = UNITY_CLI_EXIT.get(exit_code, (None, False))
    code = unity_cli_error_code(envelope)
    label = f'exit {exit_code} {name or "UNKNOWN"}' + (f' ({code})' if code else '')
    if exit_code == 0:
        if isinstance(envelope, dict) and envelope.get('success') is False:
            return 'FAIL', f'{label} but the envelope says success false', False
        return 'PASS', label, False
    if name is None:
        return 'UNVERIFIED', f'{label}: not an exit code of the 1.1 table', False
    if retryable:
        return 'UNVERIFIED', f'{label}: the CLI marks it retryable', True
    if exit_code in UNITY_CLI_NO_RUN:
        return 'UNVERIFIED', f'{label}: nothing ran', False
    return 'FAIL', label, False
