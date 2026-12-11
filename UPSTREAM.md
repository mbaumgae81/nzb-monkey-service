# Upstream and local changes

- monkey: Tensai75/nzb-monkey-go commit 149551416b1c7f87f3a7d456ba33dcaf71072f47.
- libs/nntp: v0.1.5, 72813847e87fe715db79680a7de7f37847a79f25.
- libs/nntpPool: v0.1.3, 5df6e0158ad60a41e88dbb8311636b6ef1f0cb0f.

Original LICENSE files are included alongside each component.

nntp.Conn.Abort closes the transport without reading or writing NNTP protocol data. Pool Close uses this abort rather than asynchronous Quit. Closed markers use atomics. Canceled Get does not close the shared pool; connection acquisition observes context cancellation.

Regression: fake NNTP server delays Overview while the wrapper is closed, including concurrent Close callers and canceled Get. Docker build executes isolated nntp TestAbort and complete pool race tests with -count=10. Full nntp upstream network TestBasics requires an external server and is not part of offline build validation.

Scope: protocol operations on one Conn remain sequential by contract. No claim that every possible race in the upstream direct-search scanner is fixed; this corrects the demonstrated concurrent buffered-reader access caused by pool Close. Graceful Quit remains available for exclusively owned idle connections.
