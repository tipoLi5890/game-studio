# targets: unreal-config-logs/scripts/log_scan.py, unreal-editor-python/scripts/editor_run.py
def judge(found, fail_on_warning):
    """The reasons a set of markers fails: Fatal and Error lines, Warning lines when asked, a
    FAIL sentinel, a non-zero automation exit code."""
    reasons = []
    if found['fatal']:
        reasons.append(f'{len(found["fatal"])} Fatal line(s)')
    if found['error']:
        reasons.append(f'{len(found["error"])} Error line(s)')
    if fail_on_warning and found['warning']:
        reasons.append(f'{len(found["warning"])} Warning line(s)')
    if any(state == 'FAIL' for _, state, _ in found['sentinel']):
        reasons.append('the script printed UNREAL_DEV_FAIL')
    if any(code != 0 for _, code in found['tests_exit']):
        reasons.append('the automation run ended with a non-zero exit code')
    return reasons
