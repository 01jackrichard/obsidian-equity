import os

css_to_append = """
/* =========================================================================
   Sidebar Navigation: Section Separator & Kite Indicator
   ========================================================================= */
.nav-caption-admin {
  margin-top: 18px !important;
  padding-top: 14px !important;
  border-top: 1px solid rgba(255, 255, 255, 0.08) !important;
}

.sidebar-kite-indicator {
  display: inline-block;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  margin-left: auto;
  margin-right: 6px;
  flex-shrink: 0;
}

.sidebar-kite-indicator.live {
  background: #10b981;
  box-shadow: 0 0 8px #10b981;
  animation: kiteLivePulse 2s infinite ease-in-out;
}

.sidebar-kite-indicator.paper {
  background: #f59e0b;
  box-shadow: 0 0 6px rgba(245, 158, 11, 0.6);
}

@keyframes kiteLivePulse {
  0%, 100% { opacity: 1; transform: scale(1); }
  50% { opacity: 0.6; transform: scale(1.2); }
}

.nav-arrow {
  margin-left: auto;
  opacity: 0.45;
  transition: opacity 0.15s ease, transform 0.15s ease;
}

.organized-workspace .sidebar nav a:hover .nav-arrow,
.organized-workspace .sidebar nav a.active .nav-arrow {
  opacity: 0.95;
  transform: translateX(2px);
}

/* =========================================================================
   Dedicated Zerodha Gateway Suite
   ========================================================================= */
.zerodha-hero-card {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 20px;
  flex-wrap: wrap;
}

.zerodha-hero-actions {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 12px;
}

.zerodha-action-btns {
  display: flex;
  align-items: center;
  gap: 10px;
}

.zerodha-funds-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
  gap: 14px;
  margin-top: 12px;
}

.funds-stat-box {
  background: rgba(15, 23, 42, 0.55);
  border: 1px solid rgba(255, 255, 255, 0.08);
  border-radius: 10px;
  padding: 16px 18px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.funds-stat-box.highlight {
  border-color: rgba(56, 189, 248, 0.4);
  background: linear-gradient(135deg, rgba(56, 189, 248, 0.08), rgba(15, 23, 42, 0.7));
  box-shadow: 0 4px 20px rgba(0, 0, 0, 0.25);
}

.funds-stat-box span {
  font-size: 0.8rem;
  color: #94a3b8;
  text-transform: uppercase;
  letter-spacing: 0.04em;
}

.funds-stat-box strong {
  font-size: 1.45rem;
  font-weight: 700;
  color: #f8fafc;
  letter-spacing: -0.01em;
}

.funds-stat-box small {
  font-size: 0.75rem;
  color: #64748b;
}

.zerodha-unconnected-notice {
  display: flex;
  align-items: flex-start;
  gap: 14px;
  padding: 18px 20px;
  background: rgba(15, 23, 42, 0.6);
  border: 1px solid rgba(56, 189, 248, 0.2);
  border-radius: 10px;
  color: #94a3b8;
  margin-top: 10px;
}

.zerodha-unconnected-notice strong {
  display: block;
  color: #f1f5f9;
  font-size: 0.95rem;
  margin-bottom: 4px;
}

.zerodha-unconnected-notice p {
  margin: 0;
  font-size: 0.85rem;
  color: #64748b;
}

.zerodha-profile-details {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
  gap: 14px;
  margin-top: 10px;
}

/* =========================================================================
   Dedicated Settings Suite
   ========================================================================= */
.settings-form {
  display: flex;
  flex-direction: column;
  gap: 20px;
  margin-top: 14px;
}

.settings-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
  gap: 18px;
}

.settings-grid label {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.settings-grid label span {
  font-size: 0.85rem;
  font-weight: 600;
  color: #cbd5e1;
}

.settings-grid label input,
.settings-grid label select {
  background: #0b111e;
  border: 1px solid rgba(255, 255, 255, 0.12);
  color: #f8fafc;
  border-radius: 8px;
  padding: 10px 14px;
  font-size: 0.92rem;
  outline: none;
  transition: border-color 0.15s ease, box-shadow 0.15s ease;
}

.settings-grid label input:focus,
.settings-grid label select:focus {
  border-color: #38bdf8;
  box-shadow: 0 0 10px rgba(56, 189, 248, 0.25);
}

.settings-grid label small {
  font-size: 0.75rem;
  color: #64748b;
  line-height: 1.35;
}

.settings-audio-toggles {
  background: rgba(11, 17, 30, 0.6);
  border: 1px solid rgba(255, 255, 255, 0.08);
  border-radius: 10px;
  padding: 18px 20px;
}

.settings-audio-toggles h4 {
  font-size: 0.92rem;
  font-weight: 600;
  color: #f1f5f9;
  margin-bottom: 14px;
}

.audio-toggle-row {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
  gap: 12px;
}

.checkbox-toggle {
  display: flex;
  align-items: center;
  gap: 10px;
  cursor: pointer;
  font-size: 0.88rem;
  color: #cbd5e1;
}

.checkbox-toggle input[type="checkbox"] {
  width: 17px;
  height: 17px;
  accent-color: #38bdf8;
  cursor: pointer;
}

.profile-info-row {
  display: flex;
  align-items: center;
  gap: 24px;
  background: rgba(11, 17, 30, 0.6);
  border: 1px solid rgba(255, 255, 255, 0.08);
  border-radius: 10px;
  padding: 18px 20px;
  flex-wrap: wrap;
}

.profile-info-row span {
  display: block;
  font-size: 0.8rem;
  color: #64748b;
  text-transform: uppercase;
  letter-spacing: 0.04em;
}

.profile-info-row strong {
  display: block;
  font-size: 1.05rem;
  color: #f1f5f9;
  margin-top: 2px;
}

/* =========================================================================
   Personalised Master Dashboard
   ========================================================================= */
.executive-hero-card {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 20px;
  flex-wrap: wrap;
}

.executive-hero-stats {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 10px;
}

.exec-quick-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

.executive-kpi-grid {
  display: grid;
  grid-template-columns: repeat(5, 1fr);
  gap: 14px;
}

@media (max-width: 1200px) {
  .executive-kpi-grid {
    grid-template-columns: repeat(3, 1fr);
  }
}

@media (max-width: 768px) {
  .executive-kpi-grid {
    grid-template-columns: 1fr;
  }
}

.mm-kpi-card.highlight-card {
  background: linear-gradient(135deg, rgba(56, 189, 248, 0.1), rgba(15, 23, 42, 0.85)) !important;
  border-color: rgba(56, 189, 248, 0.35) !important;
  box-shadow: 0 4px 24px rgba(0, 0, 0, 0.35) !important;
}

/* Master Control Center */
.master-control-card {
  background: rgba(11, 17, 30, 0.7);
  border: 1px solid rgba(255, 255, 255, 0.1);
}

.master-control-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
  gap: 14px;
  margin-top: 14px;
}

.control-box {
  background: rgba(15, 23, 42, 0.6);
  border: 1px solid rgba(255, 255, 255, 0.08);
  border-radius: 10px;
  padding: 16px 18px;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 14px;
}

.control-box.danger-box {
  background: rgba(239, 68, 68, 0.05);
  border-color: rgba(239, 68, 68, 0.3);
}

.control-info strong {
  display: block;
  font-size: 0.95rem;
  color: #f1f5f9;
  margin-bottom: 4px;
}

.control-info small {
  display: block;
  font-size: 0.78rem;
  color: #64748b;
  line-height: 1.35;
}

/* Trade History Filter Bar */
.history-filter-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  margin: 14px 0;
  flex-wrap: wrap;
}

.search-input-box {
  display: flex;
  align-items: center;
  gap: 10px;
  background: #0b111e;
  border: 1px solid rgba(255, 255, 255, 0.12);
  border-radius: 8px;
  padding: 8px 14px;
  flex: 1;
  min-width: 240px;
  max-width: 440px;
}

.search-input-box svg {
  color: #64748b;
}

.search-input-box input {
  background: transparent;
  border: none;
  outline: none;
  color: #f8fafc;
  font-size: 0.88rem;
  width: 100%;
}

.filter-pill-group {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}

.filter-pill-group button {
  background: rgba(255, 255, 255, 0.04);
  border: 1px solid rgba(255, 255, 255, 0.08);
  color: #94a3b8;
  border-radius: 6px;
  padding: 6px 12px;
  font-size: 0.8rem;
  cursor: pointer;
  transition: all 0.15s ease;
}

.filter-pill-group button:hover {
  background: rgba(255, 255, 255, 0.08);
  color: #f1f5f9;
}

.filter-pill-group button.active {
  background: rgba(56, 189, 248, 0.15);
  border-color: rgba(56, 189, 248, 0.4);
  color: #38bdf8;
  font-weight: 600;
}

/* Dashboard Split Grid (Activities & Users) */
.dashboard-split-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(420px, 1fr));
  gap: 20px;
}

@media (max-width: 768px) {
  .dashboard-split-grid {
    grid-template-columns: 1fr;
  }
}

.activity-stream-wrap {
  display: flex;
  flex-direction: column;
  gap: 10px;
  max-height: 420px;
  overflow-y: auto;
  margin-top: 10px;
  padding-right: 4px;
}

.activity-item {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  padding: 10px 14px;
  background: rgba(15, 23, 42, 0.5);
  border: 1px solid rgba(255, 255, 255, 0.06);
  border-radius: 8px;
}

.activity-icon-badge {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  border-radius: 6px;
  background: rgba(56, 189, 248, 0.15);
  color: #38bdf8;
  flex-shrink: 0;
  margin-top: 2px;
}

.activity-icon-badge.audit {
  background: rgba(168, 85, 247, 0.15);
  color: #c084fc;
}

.activity-body {
  flex: 1;
}

.activity-meta {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.activity-meta strong {
  font-size: 0.85rem;
  color: #e2e8f0;
}

.activity-meta small {
  font-size: 0.72rem;
  color: #64748b;
}

.activity-body p {
  margin: 4px 0 0 0;
  font-size: 0.8rem;
  color: #94a3b8;
  word-break: break-word;
}
"""

with open('apps/web/app/workspace-layout.css', 'a', encoding='utf-8') as f:
    f.write(css_to_append)

print('Appended CSS cleanly!')
