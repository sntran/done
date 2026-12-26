#!/usr/bin/env python3
"""Qualify public Node semantics under pinned Node and the exact dOne image."""
import argparse
from contextlib import ExitStack
import json
import os
from pathlib import Path
import shutil
import socket
import sys
import tempfile

from bootstrap import ROOT, sha256
from node_release import prepare_release
from node_compat import child_node_path, execute, extract, runtime_identity

CASES = {
    'node_structured_clone.mjs': 'STRUCTURED_CLONE_PASS\n',
    'node_fs_compat.cjs': 'NODE_FS_COMPAT_PASS\n',
    'node_fs_access_ancestry.cjs': 'NODE_FS_ACCESS_ANCESTRY_PASS\n',
    'node_callbacks.cjs': 'NODE_CALLBACKS_PASS\n',
    'node_buffer_threads.cjs': 'NODE_BUFFER_THREAD_PASS\n',
    'node_async_ancestry.cjs': 'NODE_ASYNC_ANCESTRY_PASS\n',
    'node_async_iterator_close.cjs': 'NODE_ASYNC_ITERATOR_PASS\n',
    'node_child_process.cjs': 'NODE_CHILD_PROCESS_PASS\n',
    'node_write_validation.cjs': 'NODE_WRITE_VALIDATION_PASS\n',
    'node_filehandle_read_edges.cjs': 'NODE_FILEHANDLE_READ_EDGES_PASS\n',
    'node_file_times.cjs': 'NODE_FILE_TIMES_PASS\n',
    'abi/node/invalid-library.cjs': 'NODE_NATIVE_ADDON_BAD_HEADER_PASS\n',
    'node_directory.cjs': 'NODE_DIRECTORY_PASS\n',
    'node_type_brands.cjs': 'NODE_TYPE_BRANDS_PASS\n',
    'node_util_edges.cjs': 'NODE_UTIL_EDGES_PASS\n',
    'node_module_paths.cjs': 'NODE_MODULE_PATHS_PASS\n',
    'node_key_slots.cjs': 'NODE_KEY_SLOTS_PASS\n',
    'node_json_require.cjs': 'NODE_JSON_REQUIRE_PASS\n',
    'node_number_format.cjs': 'NODE_NUMBER_FORMAT_PASS\n',
    'node_readfile_buffer.cjs': 'NODE_READFILE_BUFFER_PASS\n',
    'node_cipher_modes.cjs': 'NODE_CIPHER_MODES_PASS\n',
    'node_decipher_final.cjs': 'NODE_DECIPHER_FINAL_PASS\n',
    'node_message_pause.cjs': 'NODE_MESSAGE_PAUSE_PASS\n',
    'node_broadcastchannel_reopen.cjs': 'NODE_BROADCAST_REOPEN_PASS\n',
    'node_broadcastchannel_getter.cjs': 'NODE_BROADCAST_GETTER_PASS\n',
    'node_broadcastchannel_receive.cjs': 'BroadcastChannel receive queue passed\n',
    'node_broadcastchannel_errors.cjs': 'BroadcastChannel argument and closed-state errors: pass\n',
    'node_bootstrap_global.cjs': 'NODE_BOOTSTRAP_GLOBAL_PASS\n',
    'node_global_surface.cjs': 'NODE_GLOBAL_SURFACE_PASS\n',
    'node_replaceable_globals.cjs': 'NODE_REPLACEABLE_GLOBALS_PASS\n',
    'node_import_resolution.mjs': 'NODE_IMPORT_RESOLUTION_PASS\n',
    'node_worker_data_url.cjs': 'NODE_WORKER_DATA_URL_PASS\n',
    'node_worker_cwd.cjs': 'NODE_WORKER_CWD_PASS\n',
    'node_worker_tla.cjs': 'NODE_WORKER_TLA_PASS\n',
    'node_array_from_async.cjs': 'NODE_ARRAY_FROM_ASYNC_PASS\n',
    'node_proxy_inspection.cjs': 'NODE_PROXY_INSPECTION_PASS\n',
    'node_buffer_detach.cjs': 'NODE_BUFFER_DETACH_PASS\n',
    'node_string_decoder.cjs': 'NODE_STRING_DECODER_PASS\n',
    'node_uncaught_tick.cjs': 'NODE_UNCAUGHT_TICK_PASS\n',
    'node_tick_receiver.cjs': 'NODE_TICK_RECEIVER_PASS\n',
    'node_inspect_symbol_keys.cjs': 'NODE_INSPECT_SYMBOL_KEYS_PASS\n',
    'node_inspect_intrinsics.cjs': 'NODE_INSPECT_INTRINSICS_PASS\n',
    'node_inspect_getter.cjs': 'NODE_INSPECT_GETTER_PASS\n',
    'node_inspect_depth.cjs': 'NODE_INSPECT_DEPTH_PASS\n',
    'node_inspect_errors.cjs': 'NODE_INSPECT_ERRORS_PASS\n',
    'node_inspect_values.cjs': 'NODE_INSPECT_VALUES_PASS\n',
    'node_format_owner.cjs': 'NODE_FORMAT_OWNER_PASS\n',
    'node_util_callsites.cjs': 'NODE_UTIL_CALLSITES_PASS\n',
    'node_buffer_fill.cjs': 'NODE_BUFFER_FILL_PASS\n',
    'node_zlib_contract.cjs': 'NODE_ZLIB_CONTRACT_PASS\n',
    'node_style_text.cjs': 'NODE_STYLE_TEXT_PASS\n',
    'node_environment_clone.cjs': 'NODE_ENVIRONMENT_CLONE_PASS\n',
    'node_resources.mjs': 'RESOURCE_MANAGEMENT_PASS\n',
    'node_resources.cjs': 'COMMONJS_RESOURCE_PASS\n',
    'node_worker_collections.cjs': 'WORKER_COLLECTIONS_PASS\n',
    'node_assert_diagnostics.cjs': 'PASS assertion source expressions, metadata, and explicit messages\n',
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    identity_source = parser.add_mutually_exclusive_group()
    identity_source.add_argument('--candidate', action='store_true')
    identity_source.add_argument('--candidate-record', type=Path,
                                 help='verify a saved image independently of an ongoing build')
    parser.add_argument('--include-node-cli', action='store_true',
                        help='also qualify the explicit Node command entry point')
    parser.add_argument('--output', type=Path)
    options = parser.parse_args()
    artifact, identity, loader = runtime_identity(options.candidate, record=options.candidate_record)
    filename = ('saved-' + identity['sha256'] + '.json' if options.candidate_record else
                'candidate-results.json' if options.candidate else 'results.json')
    output = options.output or ROOT / 'build/node-features' / filename
    output = output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    logs = output.parent / (output.stem + '-logs')
    logs.mkdir(exist_ok=True)
    pin = json.loads((ROOT / 'tests/node_compat.json').read_text())['node']
    report = dict(artifact_sha256=identity['sha256'], artifact_source=('record' if options.candidate_record else
                            'candidate' if options.candidate else 'export'),
                  node_reference_pin=pin, node_cli=options.include_node_cli, fixtures={}, runs=[], passed=False,
                  runner_sha256=sha256(Path(__file__)), loader_sha256=sha256(loader))
    with ExitStack() as cleanup, tempfile.TemporaryDirectory(prefix='run-', dir=output.parent) as temporary:
        work = Path(temporary)
        node = extract(pin, work) / 'bin/node'
        report['reference_sha256'] = sha256(node)
        # CTS/XTS option validation and namespaced inspect tags appeared after the primary reference pin.
        newer = prepare_release('26.15.0', 'linux-x64')
        newer_node = Path(newer['root']) / 'bin/node'
        cleanup.callback(shutil.rmtree, Path(newer['root']).parent)
        report['newer_reference'] = dict(version=newer['version'], archive_sha256=newer['archive_sha256'],
                                          executable_sha256=sha256(newer_node))
        newer_dispatch = child_node_path(work / 'newer-node-bin', [newer_node])
        dispatch = {
            'node': child_node_path(work / 'node-bin', [node]),
            'done': child_node_path(work / 'done-bin', [loader, '-', artifact, 'node']),
        }
        cases = CASES.copy()
        # Use a host probe, not dOne's possibly incomplete interface list.
        try:
            with socket.socket(socket.AF_INET6) as probe:
                probe.bind(('::1', 0))
        except OSError as error:
            report['ipv6_not_run'] = str(error)
        else:
            cases['node_ipv6_interfaces.cjs'] = 'NODE_IPV6_INTERFACES_PASS\n'
        for name, expected in cases.items():
            use_newer = name in {'node_cipher_modes.cjs', 'node_inspect_errors.cjs'}
            reference = newer_node if use_newer else node
            source = ROOT / 'tests' / name
            path = work / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(source.read_bytes())
            report['fixtures'][name] = sha256(path)
            modes = [('node', 'node'), ('done', 'run')]
            if options.include_node_cli:
                modes.append(('done', 'node'))
            for label, mode in modes:
                environment = {k: v for k, v in os.environ.items()
                               if k in {'PATH', 'HOME', 'TMPDIR', 'LANG', 'LC_ALL', 'TZ'}}
                environment.update(DENO_DIR=str(work / 'cache' / label / mode / name), NO_COLOR='1', DENO_NO_UPDATE_CHECK='1')
                child = newer_dispatch if use_newer and label == 'node' else dispatch[label]
                environment['PATH'] = child['directory'] + os.pathsep + environment.get('PATH', '')
                # The fixture creates its own node_modules instead of using a registry.
                run_options = ['--node-modules-dir=manual'] if name == 'node_import_resolution.mjs' else []
                command = ([str(reference), str(path)] if label == 'node' else
                           [str(loader), str(artifact), 'node', str(path)] if mode == 'node' else
                           [str(loader), str(artifact), 'run', '-A', '--quiet', *run_options, str(path)])
                if name == 'node_uncaught_tick.cjs' and label == 'done':
                    command.append('--check-config')
                if name == 'node_filehandle_read_edges.cjs' and label == 'done':
                    command.append('--check-intrinsic-bounds')
                if name == 'node_global_surface.cjs' and label == 'done':
                    command.append('--web' if mode == 'run' else '--done')
                result = execute(command, environment, work, 30, logs, label + '-' + mode + '-' + name.replace('/', '-'))
                result.update(runtime=label, mode=mode, fixture=name,
                              reference_version=newer['version'] if use_newer else pin['version'])
                result['passed'] = (result['status'] == 'pass' and result['stdout'] == expected
                                    and sha256(path) == sha256(source) == report['fixtures'][name])
                report['runs'].append(result)
                print(f"{label} {mode} {name}: {'pass' if result['passed'] else 'FAIL'} ({result['status']}, {result['seconds']}s)", flush=True)
        if options.include_node_cli:
            probes = [
                ('version', ['--version'], 'v' + pin['version'] + '\n'),
                ('eval-arguments', ['-e', 'console.log(JSON.stringify(process.argv.slice(1)))',
                                    '--', 'two words', '--flag'], '["two words","--flag"]\n'),
                ('esm-eval', ['--input-type=module', '-e',
                              'import {basename} from "node:path"; console.log(basename("a/b"))'], 'b\n'),
            ]
            for fixture, variants in [
                ('node_expose_internals.cjs', [
                    ('hidden', [], 'node-expose-internals:hidden'),
                    ('exposed', ['--expose-internals'], 'node-expose-internals:exposed'),
                ]),
                ('node_readfile_stat.cjs', [
                    ('exposed', ['--expose-internals'], 'NODE_READFILE_STAT_PASS'),
                ]),
                ('node_dirent_binding.cjs', [
                    ('exposed', ['--expose-internals'], 'NODE_FS_DIRENTS_PASS'),
                ]),
                ('node_sparse_array_inspect.cjs', [
                    ('exposed', ['--expose-internals'], 'NODE_SPARSE_ARRAY_INSPECT_PASS'),
                ]),
                ('node_js_stream.cjs', [
                    ('exposed', ['--expose-internals'], 'NODE_JS_STREAM_PASS'),
                ]),
                ('node_weak_preview.cjs', [
                    ('exposed', ['--expose-internals'], 'NODE_WEAK_PREVIEW_PASS'),
                ]),
                ('node_iterator_preview.cjs', [
                    ('exposed', ['--expose-internals'], 'NODE_ITERATOR_PREVIEW_PASS'),
                ]),
                ('node_hash_handle.cjs', [
                    ('exposed', ['--expose-internals'], 'NODE_HASH_HANDLE_PASS'),
                ]),
                ('node_worker_control.cjs', [
                    ('hidden', [], 'NODE_WORKER_CONTROL_PASS'),
                    ('exposed', ['--expose-internals'], 'NODE_WORKER_CONTROL_PASS'),
                ]),
                ('node_worker_environment_data.cjs', [
                    ('hidden', [], 'NODE_WORKER_ENVIRONMENT_DATA_PASS'),
                    ('exposed', ['--expose-internals'], 'NODE_WORKER_ENVIRONMENT_DATA_PASS'),
                ]),
                ('node_global_flags.cjs', [
                    ('hidden', [], 'NODE_GLOBAL_FLAGS_PASS'),
                    ('exposed', ['--expose-internals', '--expose-gc'], 'NODE_GLOBAL_FLAGS_PASS'),
                    ('negated', ['--expose_gc', '--no-expose-gc'], 'NODE_GLOBAL_FLAGS_PASS'),
                ]),
            ]:
                source = ROOT / 'tests' / fixture
                path = work / fixture
                path.write_bytes(source.read_bytes())
                report['fixtures'][fixture] = sha256(path)
                for mode, flags, marker in variants:
                    args = [*flags, str(path), mode]
                    if fixture == 'node_global_flags.cjs':
                        args.extend(flags)
                    probes.append((fixture + '-' + mode, args, marker + '\n'))
            for name, arguments, expected in probes:
                for label, prefix in [('node', [str(node)]), ('done', [str(loader), str(artifact), 'node'])]:
                    environment = {k: v for k, v in os.environ.items()
                                   if k in {'PATH', 'HOME', 'TMPDIR', 'LANG', 'LC_ALL', 'TZ'}}
                    environment.update(DENO_DIR=str(work / 'cli-cache' / label / name),
                                       DENO_NO_UPDATE_CHECK='1', NO_COLOR='1')
                    environment['PATH'] = dispatch[label]['directory'] + os.pathsep + environment.get('PATH', '')
                    result = execute(prefix + arguments, environment, work, 30, logs, label + '-cli-' + name)
                    result.update(runtime=label, mode='node', probe=name)
                    result['passed'] = result['status'] == 'pass' and result['stdout'] == expected
                    report['runs'].append(result)
                    print(f"{label} CLI {name}: {'pass' if result['passed'] else 'FAIL'} ({result['status']}, {result['seconds']}s)", flush=True)
        report['unchanged'] = (all(sha256(work / name) == digest == sha256(ROOT / 'tests' / name)
                                   for name, digest in report['fixtures'].items())
                               and sha256(artifact) == identity['sha256']
                               and sha256(node) == report['reference_sha256']
                               and sha256(newer_node) == report['newer_reference']['executable_sha256']
                               and sha256(Path(__file__)) == report['runner_sha256']
                               and sha256(loader) == report['loader_sha256'])
        report['passed'] = report['unchanged'] and all(row['passed'] for row in report['runs'])
    output.write_text(json.dumps(report, indent=2) + '\n')
    print('Evidence: ' + str(output))
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    sys.exit(main())
