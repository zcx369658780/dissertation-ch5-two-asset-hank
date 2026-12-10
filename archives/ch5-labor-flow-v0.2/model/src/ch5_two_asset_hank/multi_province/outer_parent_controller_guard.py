"""Auxiliary parent-only call guard; not OS isolation or run authority.

The native adapter shares two non-scientific primitives with the old toy
supervisor. Permit those exact functions without admitting the toy runner or
any HA phase. Source identity must still be checked by the bundle loader.
"""

NATIVE_PRIMITIVES = 'src/ch5_two_asset_hank/multi_province/temp31_toy_supervisor.py'
DATA_ENTRIES = frozenset({
    ('exports/matlab_faithful_two_asset_ha.py', '__post_init__'),
    ('src/ch5_two_asset_hank/contracts.py', '__post_init__'),
    *[('src/ch5_two_asset_hank/multi_province/temp31_ha_taxfree_bootstrap.py', name)
      for name in ('__post_init__', 'validate_effective_wage_record', 'require_netwage_inputs')],
})
CHILD_ONLY = frozenset({'_drive_origin_phases', 'initializer', 'hjb', 'kfe', 'aggregate', 'at_tax', 'reply'})


def make_parent_profile(*, metadata_paths, class_bodies, stage, forbidden):
    """Build a profile callback with immutable, caller-verified source metadata.

    Installation/removal remains the controller's responsibility. This does not
    execute code, consume a decision, load a DLL, or permit a scientific retry.
    """
    metadata_paths = frozenset(metadata_paths)
    class_bodies = frozenset(class_bodies)

    def profile(frame, event, arg):
        code = frame.f_code
        filename = code.co_filename
        if event != 'call' or not filename.startswith('ch5-verified://'):
            return
        path = filename.split('/', 3)[-1]
        name = code.co_name
        qualname = code.co_qualname
        allowed = (name == '<module>'
                   or (path, name, code.co_firstlineno) in class_bodies
                   or path in metadata_paths
                   or (path, name) in DATA_ENTRIES)
        if path == NATIVE_PRIMITIVES and qualname == name:
            if name == '_require':
                allowed = True
            elif name == '_kernel' and stage() == 'EXECUTION':
                allowed = True
        if qualname.startswith('_OriginalHABackend.') or name in CHILD_ONLY:
            allowed = False
        if not allowed:
            forbidden.append((path, name))
            raise RuntimeError('NO_SCIENCE_IN_PARENT_CONTROLLER')

    return profile
