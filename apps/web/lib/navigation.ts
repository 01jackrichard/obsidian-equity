// apps/web/lib/navigation.ts

export interface NavSection {
  label: string;
  home: string;
  pages: string[];
  group: 'workspace' | 'admin';
  description?: string;
}

export const groups = [
  {
    title: 'TRADING WORKSPACE',
    items: [
      ['overview', 'Overview'],
      ['markets', 'Markets & Charts'],
      ['trade', 'Auto-Trade Builder'],
      ['nifty50-auto-trade', 'Auto trade NIFTY 50 Stocks'],
      ['fo-auto-trade', 'Auto trade All F&O Stocks'],
      ['nifty500-auto-trade', 'Auto trade Nifty 500 stocks'],
      ['sessions', 'Trades & P&L'],
      ['zerodha', 'Zerodha Kite'],
    ],
  },
  {
    title: 'MANAGEMENT & CONTROLS',
    items: [
      ['master-dashboard', 'Master Dashboard'],
      ['devices', 'Execution Node'],
      ['settings', 'Website Settings'],
    ],
  },
];

export const titles: Record<string, string> = {
  // Top 4 Workspace items
  overview: 'Overview',
  markets: 'Markets & Live Charts',
  'market-watch': 'Markets & Live Charts',
  'instrument-explorer': 'Markets & Live Charts',
  'options-chain': 'Markets & Live Charts',
  trade: 'Auto-Trade Builder',
  'create-strategy': 'Auto-Trade Builder',
  'strategy-lab': 'Auto-Trade Builder',
  strategies: 'Auto-Trade Builder',
  'nifty50-auto-trade': 'Auto trade NIFTY 50 Stocks',
  'fo-auto-trade': 'Auto trade All F&O Stocks',
  'nifty500-auto-trade': 'Auto trade Nifty 500 stocks',
  sessions: 'Trades & P&L',
  'automation-sessions': 'Trades & P&L',
  'active-session-monitor': 'Trades & P&L',
  'trading-terminal': 'Trades & P&L',
  'open-positions': 'Trades & P&L',
  'order-book': 'Trades & P&L',
  'trade-book': 'Trades & P&L',
  portfolio: 'Trades & P&L',
  analytics: 'Trades & P&L',
  fundamental: 'Daily Risk Rules',
  'risk-centre': 'Daily Risk Rules',

  // Dedicated Zerodha
  zerodha: 'Zerodha Kite Connect',
  broker: 'Zerodha Kite Connect',
  'broker-connections': 'Zerodha Kite Connect',
  'funds-margins': 'Zerodha Kite Connect',

  // Bottom Management items
  'master-dashboard': 'Personalised Master Dashboard',
  dashboard: 'Personalised Master Dashboard',
  'executive-dashboard': 'Personalised Master Dashboard',
  devices: 'Execution Node & Machines',
  'execution-nodes': 'Execution Node & Machines',
  settings: 'Website Settings',
  'account-settings': 'Website Settings',
  'security-settings': 'Website Settings',
  'audit-logs': 'Audit & Activity',
  notifications: 'Notifications',
};

// Top 4 Workspace + Zerodha, Bottom Master Dashboard + Settings
export const sections: NavSection[] = [
  // Top Section: 4 Core Trading Items + Zerodha
  {
    label: 'Overview',
    home: 'overview',
    pages: ['overview'],
    group: 'workspace',
  },
  {
    label: 'Markets & Charts',
    home: 'markets',
    pages: ['markets', 'market-watch', 'instrument-explorer', 'options-chain'],
    group: 'workspace',
  },
  {
    label: 'Auto-Trade',
    home: 'trade',
    pages: ['trade', 'create-strategy', 'strategy-lab', 'strategies'],
    group: 'workspace',
  },
  {
    label: 'Auto trade NIFTY 50 Stocks',
    home: 'nifty50-auto-trade',
    pages: ['nifty50-auto-trade'],
    group: 'workspace',
  },
  {
    label: 'Auto trade All F&O Stocks',
    home: 'fo-auto-trade',
    pages: ['fo-auto-trade'],
    group: 'workspace',
  },
  {
    label: 'Auto trade Nifty 500 stocks',
    home: 'nifty500-auto-trade',
    pages: ['nifty500-auto-trade'],
    group: 'workspace',
  },
  {
    label: 'Trades & P&L',
    home: 'sessions',
    pages: [
      'sessions',
      'automation-sessions',
      'active-session-monitor',
      'trading-terminal',
      'open-positions',
      'order-book',
      'trade-book',
      'portfolio',
      'analytics',
      'fundamental',
      'risk-centre',
    ],
    group: 'workspace',
  },
  {
    label: 'Zerodha Kite',
    home: 'zerodha',
    pages: ['zerodha', 'broker', 'broker-connections', 'funds-margins'],
    group: 'workspace',
  },

  // Bottom Section: Master Dashboard + Settings
  {
    label: 'Master Dashboard',
    home: 'master-dashboard',
    pages: ['master-dashboard', 'dashboard', 'executive-dashboard'],
    group: 'admin',
  },
  {
    label: 'Execution Node',
    home: 'devices',
    pages: ['devices', 'execution-nodes'],
    group: 'admin',
  },
  {
    label: 'Settings',
    home: 'settings',
    pages: ['settings', 'account-settings', 'security-settings', 'notifications', 'audit-logs'],
    group: 'admin',
  },
];

export const topSections = sections.filter(s => s.group === 'workspace');
export const bottomSections = sections.filter(s => s.group === 'admin');

export const shortTitles: Record<string, string> = {
  overview: 'Overview',
  markets: 'Markets & Charts',
  trade: 'Auto-Trade Builder',
  'create-strategy': 'Auto-Trade Builder',
  'nifty50-auto-trade': 'Auto trade NIFTY 50 Stocks',
  'fo-auto-trade': 'Auto trade All F&O Stocks',
  'nifty500-auto-trade': 'Auto trade Nifty 500 stocks',
  sessions: 'Trades & P&L',
  zerodha: 'Zerodha Kite',
  broker: 'Zerodha Kite',
  'master-dashboard': 'Master Dashboard',
  dashboard: 'Master Dashboard',
  devices: 'Execution Node',
  'execution-nodes': 'Execution Node',
  settings: 'Settings',
  'account-settings': 'Settings',
};

export const route = (slug: string) => (slug === 'overview' ? '/dashboard' : `/dashboard/${slug}`);
