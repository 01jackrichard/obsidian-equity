# Matrix Market public-page redesign — 14 November 2026

## Scope
User confirmed: redesign the intro, landing page, and Access Terminal login presentation. Preserve the existing Access Terminal radial animation and everything after login. Existing Matrix Market branding and app behavior retained.

## Reference analysis
Reference: https://titangatequity.com/ and /login. Inspected public HTML, Webflow stylesheet, main stylesheet and the public GSAP application script. This is source-level analysis; no new browser screenshot comparison was possible with the tools available in this session.

- Black canvas, Fellix regular display type, PP Supply Sans technical labels. No gradient headings or bright cards.
- Desktop hero is 100.5vh; centered brand; right-hand access action; roughly 6.8vw title; translucent compact anchor navigation with 40px backdrop blur. Bottom hero copy is separated by substantial negative space.
- Source video 1125882576 is the existing local hero-motion.mp4. Previous page reduced it with opacity and screen blending. New page plays the unfiltered clip at native playback speed with object-fit: cover.
- Secondary clips: 1125885537 vision, 1125885446 protection, 1125885665 access. Exact public sources recorded in media-sources.json. Served locally, with static first-second poster frames and reduced-motion handling. Secondary clips load on approach and pause away from the viewport.
- Reference loader uses short uppercase scramble text, a compact central wordmark, and staggered letter dissolution. Recreated using React/CSS with a 2.35-second first-visit sequence, Escape/Skip control, session persistence, and existing replay event/query support. No fabricated backend progress. Intro is absent without JavaScript and has a CSS timeout fallback.
- Reference login is full-viewport footage with restrained transparent fields, underlined borders, small labels, and a compact form. Matrix retains correctly typed password fields and optional MFA. MFA is progressively disclosed to keep the default form short.
- Reference lower sections use large typography, alternating media/text, fine dividers, generous spacing, a four-part process, and an oversized dark closing statement. Adapted the content to the actual trading workspace instead of repeating unrelated private-equity claims or performance statistics.
- FAQ is near the bottom, immediately before the footer. Six Matrix-specific questions use native accessible disclosure elements.

## Implementation
Main page: apps/web/app/page.tsx and app/titangate.css.
Login: components/auth-form.tsx and app/access-terminal.css.
Motion: components/public-atmosphere.tsx, public-reveals.tsx, stairs-preloader.tsx.
Public styles use matrix-site/matrix-access or uniquely prefixed mx selectors. Global dashboard styles and public navigation/Brand component were not edited.

## Verification
Production Next.js build and TypeScript passed. Preservation hashes confirm existing dashboard files, backend services, other components, and radial-glow-button.tsx are unchanged. The authentication submit handler matches its pre-edit version byte for byte. Snapshot manifest is retained with the design records; original public-file snapshots were subsequently archived in backups/obsolete-source-2026-11-14.zip.

## Remaining verification / publication
Desktop/mobile visual review and live authentication were not exercised: the session has no supported browser automation/inspection tool. A local preview is prepared for user review. This is a local implementation, not a Railway deployment; the folder has no Git metadata or configured Railway CLI. Existing live deployment is unchanged.

Final HTTP checks: landing, login, recovery, about/features, markets, news, terms/privacy and local fonts/posters respond successfully. All four MP4s return HTTP 206 for byte-range requests. Removed the inherited nonexistent /pricing link from the new footer, using the existing /features destination. Preview: http://127.0.0.1:3000/ (intro replay: /?intro=1).

## Typography and intro correction — 14 November 2026
Re-inspected the reference inline loader CSS, Webflow type variables, and loader/hero JS. The earlier implementation used approximate spacing and an oversized separate wordmark; those were replaced.

Reference measurements applied: desktop headline 6.8vw, line height 0.9, tracking -0.3vw, max width 40vw; body Fellix regular; technical text PP Supply Sans. Hero anchor text 0.75rem, tracking 0.2rem, uppercase. Invitation block 26rem wide, 1.4rem type, 1.1 line height, wrapping inline with its heading and muted gradient text. Responsive headline 10vw/tablet and 15vw/mobile, with anchor navigation hidden at the reference breakpoint.

Intro now uses the reference twelve-column horizontal layout (3/2/2/2/2 with a one-column gap), 0.6rem technical type, and a compact supplied Obsidian mark. Mobile stacks those columns as the reference does. Text resolve: 640ms with 108ms offsets; exit scramble: 560ms; compact logo clears before the hero. Returning visits use a short 350ms intro. Fonts explicitly preload and gate the sequence with bounded fallback. Escape/click skip, reduced motion, timer cleanup, and no-JavaScript handling retained. All motion buttons remain absent.

Browser inspection remains unavailable in this session, despite the user having an open built-in tab. Verification is build/source/HTTP based; no claim of a pixel-verified match.
