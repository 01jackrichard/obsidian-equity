# Landing-page audit — 14 November 2026

Fixed verified issues:
- Brand and unchanged Access Terminal button could overlap on narrow screens. They now occupy separate rows below 481px; tablet alignment also avoids the centered-brand collision.
- Intro-covered page elements could still receive keyboard focus. Background siblings are inert during the intro and restored on skip, completion and cleanup.
- Direct section URLs unnecessarily replayed the full intro. They now take the quick path, unless replay is explicitly requested.
- Rapid anchor clicks could calculate against font-shifted layouts. Font readiness is bounded before measurement, stale requests cancel, and resizing cancels active scroll.
- Hero replay failed to reset/pause the background. Replay is now coordinated with intro completion; videos pause on unmount.
- Reduced-motion users unnecessarily downloaded below-fold clips. Those sources now wait until motion is permitted.
- Hero text could remain invisible after a script failure. A CSS timeout restores its visibility independently of the intro timer.

Verification:
- TypeScript passed.
- Focused scroll regression harness passed: easing, scroll margin, destination focus, wheel/resize cancellation, modified click handling, reduced motion, stale font wait and cleanup.
- Local HTTP checks passed for all linked local routes, media, vector marks and font files. Video byte ranges work.
- Static HTML checked for valid anchor targets, unique IDs, one main heading, requested section order and absence of deleted controls/footer.

Limits:
No supported browser inspection/automation tool is available in this session. Responsive fixes are based on source geometry and the supplied screenshots; device screenshots, pixel comparison and manual keyboard/playback behavior are not claimed as verified. Dashboard, authentication behavior, Terms scroll component and the radial button animation are outside these changes. Railway has not been deployed.
