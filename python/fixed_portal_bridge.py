"""Drive Trinity's fixed portal pair from the Destiny park attached to its scene.

After adding the driver's Tr2StepExecuteRenderNode to a recurring TriRenderJob,
call install_fixed_portals(job, driver) once. Keep the returned binding to
toggle rendering with set_enabled(False/True) or to remove it with close().
Use one binding per driver. Physics remains owned by the park.
"""


class _PortalSync:
    def __init__(self, driver):
        self.driver = driver
        self.enabled = True
        self.closed = False

    def refresh(self):
        if self.closed or not self.enabled:
            return
        try:
            scene = self.driver.scene
            park = scene.ballpark if scene is not None else None
            get_sphere = getattr(park, "GetSphericalPortalPair", None)
            snapshot = get_sphere() if get_sphere else None
            spherical = snapshot is not None
            if not spherical:
                get_disk = getattr(park, "GetFixedPortalPair", None)
                snapshot = get_disk() if get_disk else None
            if snapshot is not None:
                _, a, b, radius = snapshot
                # Absolute doubles. The driver subtracts this frame's scene
                # origin after updating the scene, including on a crossing.
                configure = (self.driver.ConfigureSphericalPortalPair if spherical
                             else self.driver.ConfigureFixedPortalPair)
                if configure(*a, *b, radius):
                    return
            self.driver.ClearFixedPortalPair()
        except Exception:
            # A stale destination must not survive a failing render callback.
            self.driver.ClearFixedPortalPair()
            raise


class _PortalBinding:
    def __init__(self, sync, steps, callback):
        self._sync = sync
        self._steps = steps
        self._callback = callback

    def set_enabled(self, enabled):
        """Toggle the view only. The next render reads the live pair again."""
        if self._sync.closed:
            raise RuntimeError("fixed portal binding is closed")
        self._sync.enabled = bool(enabled)
        if not self._sync.enabled:
            self._sync.driver.ClearFixedPortalPair()

    def close(self):
        """Remove only this callback and immediately clear the driver's pair."""
        if self._sync.closed:
            return
        self._sync.closed = True
        for i, step in enumerate(self._steps):
            if step == self._callback:
                del self._steps[i]
                break
        self._sync.driver.ClearFixedPortalPair()
        self._steps = self._callback = self._sync.driver = None


def install_fixed_portals(job, driver):
    """Insert a TriStepPythonCB immediately before the step executing driver."""
    import trinity

    steps = job.steps
    indices = [i for i, step in enumerate(steps) if getattr(step, 'node', None) == driver]
    if driver is None or len(indices) != 1:
        raise ValueError("the job must contain exactly one render step executing the driver")
    sync = _PortalSync(driver)
    callback = trinity.TriStepPythonCB(sync.refresh)
    steps.insert(indices[0], callback)
    return _PortalBinding(sync, steps, callback)
