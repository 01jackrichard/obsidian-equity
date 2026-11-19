import os

css = """
/* =========================================================================
   Refined Animated Icon-Only Refresh Button
   ========================================================================= */
.mm-refresh-btn-refined,
.ci-refresh-btn-refined {
  display: inline-flex !important;
  align-items: center !important;
  justify-content: center !important;
  width: 36px !important;
  height: 36px !important;
  min-width: 36px !important;
  min-height: 36px !important;
  padding: 0 !important;
  border-radius: 9px !important;
  background: rgba(15, 23, 42, 0.75) !important;
  border: 1px solid rgba(56, 189, 248, 0.25) !important;
  color: #38bdf8 !important;
  cursor: pointer !important;
  position: relative !important;
  overflow: hidden !important;
  transition: all 0.22s cubic-bezier(0.16, 1, 0.3, 1) !important;
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.35), inset 0 1px 0 rgba(255, 255, 255, 0.08) !important;
}

.mm-refresh-btn-refined:hover,
.ci-refresh-btn-refined:hover {
  background: rgba(56, 189, 248, 0.14) !important;
  border-color: rgba(56, 189, 248, 0.6) !important;
  color: #7dd3fc !important;
  box-shadow: 0 0 18px rgba(56, 189, 248, 0.4), inset 0 1px 0 rgba(255, 255, 255, 0.2) !important;
  transform: translateY(-1px) !important;
}

.mm-refresh-btn-refined:hover svg,
.ci-refresh-btn-refined:hover svg {
  transform: rotate(180deg) !important;
  transition: transform 0.45s cubic-bezier(0.16, 1, 0.3, 1) !important;
}

.mm-refresh-btn-refined:active,
.ci-refresh-btn-refined:active {
  transform: translateY(0) scale(0.95) !important;
  box-shadow: 0 0 8px rgba(56, 189, 248, 0.25) !important;
}

.mm-refresh-btn-refined:disabled,
.ci-refresh-btn-refined:disabled {
  opacity: 0.55 !important;
  cursor: not-allowed !important;
  transform: none !important;
}

/* Continuous smooth spinning animation when loading */
.mm-refresh-btn-refined svg.spinning,
.mm-refresh-btn-refined svg.animate-spin,
.ci-refresh-btn-refined svg.spinning,
.ci-refresh-btn-refined svg.spin {
  animation: refinedRefreshSpin 0.75s linear infinite !important;
}

@keyframes refinedRefreshSpin {
  from {
    transform: rotate(0deg);
  }
  to {
    transform: rotate(360deg);
  }
}

/* =========================================================================
   Refined "Load Chart" Action Button
   ========================================================================= */
.mm-load-chart-btn {
  display: inline-flex !important;
  align-items: center !important;
  justify-content: center !important;
  gap: 8px !important;
  height: 40px !important;
  padding: 0 20px !important;
  border-radius: 8px !important;
  background: linear-gradient(135deg, #0284c7 0%, #2563eb 100%) !important;
  border: 1px solid rgba(255, 255, 255, 0.18) !important;
  color: #ffffff !important;
  font-size: 0.88rem !important;
  font-weight: 600 !important;
  letter-spacing: 0.02em !important;
  cursor: pointer !important;
  white-space: nowrap !important;
  box-shadow: 0 2px 14px rgba(2, 132, 199, 0.4), inset 0 1px 0 rgba(255, 255, 255, 0.25) !important;
  transition: all 0.2s cubic-bezier(0.16, 1, 0.3, 1) !important;
}

.mm-load-chart-btn:hover {
  background: linear-gradient(135deg, #0ea5e9 0%, #3b82f6 100%) !important;
  border-color: rgba(255, 255, 255, 0.32) !important;
  box-shadow: 0 0 22px rgba(56, 189, 248, 0.55), inset 0 1px 0 rgba(255, 255, 255, 0.35) !important;
  transform: translateY(-1px) !important;
}

.mm-load-chart-btn:active {
  transform: translateY(1px) scale(0.98) !important;
  box-shadow: 0 1px 6px rgba(2, 132, 199, 0.3) !important;
}

.mm-load-chart-btn svg {
  color: #e0f2fe !important;
  transition: transform 0.2s ease !important;
}

.mm-load-chart-btn:hover svg {
  transform: scale(1.15) translateY(-1px) !important;
}

/* =========================================================================
   Refined "Show All" & Batch Action Buttons
   ========================================================================= */
.ci-btn-show-all-refined {
  display: inline-flex !important;
  align-items: center !important;
  justify-content: center !important;
  gap: 8px !important;
  height: 38px !important;
  padding: 0 16px !important;
  border-radius: 8px !important;
  background: rgba(15, 23, 42, 0.8) !important;
  border: 1px solid rgba(56, 189, 248, 0.32) !important;
  color: #38bdf8 !important;
  font-size: 0.86rem !important;
  font-weight: 600 !important;
  letter-spacing: 0.015em !important;
  cursor: pointer !important;
  white-space: nowrap !important;
  box-shadow: 0 2px 10px rgba(0, 0, 0, 0.3), inset 0 1px 0 rgba(255, 255, 255, 0.06) !important;
  transition: all 0.2s cubic-bezier(0.16, 1, 0.3, 1) !important;
}

.ci-btn-show-all-refined:hover {
  background: rgba(56, 189, 248, 0.14) !important;
  border-color: rgba(56, 189, 248, 0.65) !important;
  color: #7dd3fc !important;
  box-shadow: 0 0 18px rgba(56, 189, 248, 0.38), inset 0 1px 0 rgba(255, 255, 255, 0.15) !important;
  transform: translateY(-1px) !important;
}

.ci-btn-show-all-refined:active {
  transform: translateY(0) scale(0.98) !important;
}

.ci-btn-scan-all-refined {
  display: inline-flex !important;
  align-items: center !important;
  justify-content: center !important;
  gap: 8px !important;
  height: 38px !important;
  padding: 0 18px !important;
  border-radius: 8px !important;
  background: linear-gradient(135deg, #1e40af 0%, #0369a1 100%) !important;
  border: 1px solid rgba(255, 255, 255, 0.15) !important;
  color: #f8fafc !important;
  font-size: 0.86rem !important;
  font-weight: 600 !important;
  letter-spacing: 0.015em !important;
  cursor: pointer !important;
  white-space: nowrap !important;
  box-shadow: 0 2px 12px rgba(3, 105, 161, 0.35), inset 0 1px 0 rgba(255, 255, 255, 0.2) !important;
  transition: all 0.2s cubic-bezier(0.16, 1, 0.3, 1) !important;
}

.ci-btn-scan-all-refined:hover {
  background: linear-gradient(135deg, #2563eb 0%, #0284c7 100%) !important;
  border-color: rgba(255, 255, 255, 0.25) !important;
  box-shadow: 0 0 20px rgba(56, 189, 248, 0.5), inset 0 1px 0 rgba(255, 255, 255, 0.3) !important;
  transform: translateY(-1px) !important;
}

.ci-btn-scan-all-refined:active {
  transform: translateY(0) scale(0.98) !important;
}

.ci-btn-scan-all-refined:disabled {
  opacity: 0.6 !important;
  cursor: not-allowed !important;
  transform: none !important;
}
"""

with open('apps/web/app/workspace-layout.css', 'a', encoding='utf-8') as f:
    f.write(css)

print('Appended refined button styles to workspace-layout.css!')
