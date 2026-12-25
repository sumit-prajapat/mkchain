# Design Document: Enterprise-Grade UI/UX Redesign for MKChain

## Overview

This design specification outlines a comprehensive transformation of the MKChain blockchain forensics platform from a functional interface to an enterprise-grade professional UI comparable to industry leaders like Chainalysis, Stripe, Vercel, and Linear. The redesign emphasizes dark-first aesthetics, data density, visual hierarchy, micro-interactions, and a premium user experience while maintaining performance and accessibility standards.

**Target Experience Level**: Enterprise professional - sophisticated, trustworthy, data-rich
**Primary Design Philosophy**: Dark-first, high-contrast, information-dense with breathing room
**Performance Target**: Lighthouse score 90+

---

## Main Algorithm/Workflow

```mermaid
sequenceDiagram
    participant User
    participant Landing
    participant Auth
    participant Dashboard
    participant Analysis
    participant Results
    
    User->>Landing: Visit site
    Landing->>Landing: Display hero with bg images
    Landing->>Landing: Show features/demo/pricing
    User->>Auth: Sign up/Login
    Auth->>Auth: Render split-screen auth
    Auth->>Dashboard: Redirect after auth
    Dashboard->>Dashboard: Load stats/recent analyses
    User->>Analysis: Initiate wallet analysis
    Analysis->>Results: Generate report
    Results->>Results: Display risk/graph/timeline
    Results->>User: Export PDF
```

---

## 1. DESIGN SYSTEM FOUNDATION

### 1.1 Color Palette

#### Dark Theme (Primary)

**Base Colors**:
- `--background: #0a0e14` - Deep navy base (not pure black)
- `--surface: #141922` - Elevated surfaces
- `--muted-surface: #1a2030` - Hover states
- `--card: #141922` - Card backgrounds
- `--foreground: #e2e8f0` - Primary text (bright white)
- `--muted-foreground: #94a3b8` - Secondary text

**Accent Colors**:
- `--accent-teal: #00d9ff` - Primary brand (bright cyan)
- `--accent-violet: #a78bfa` - Secondary accent (bright purple)
- `--success: #10b981` - Emerald green
- `--warning: #f59e0b` - Amber
- `--danger: #ef4444` - Red
- `--critical: #dc2626` - Dark red

**Gradients**:
- `--gradient-brand: linear-gradient(135deg, #00d9ff, #7c3aed)`
- `--gradient-primary: linear-gradient(135deg, #4facfe, #00f2fe)`
- `--gradient-premium: linear-gradient(135deg, #f093fb, #f5576c)`

**Borders & Shadows**:
- `--border: #27303f` - Subtle borders
- `--shadow-panel: 0 4px 24px rgb(0 0 0 / 40%)`
- `--shadow-lift: 0 12px 40px -12px rgb(0 0 0 / 60%)`

#### Light Theme (Secondary)

**Base Colors**:
- `--background: #f7f8fa` - Soft gray
- `--surface: #f1f4f7` - Elevated surfaces
- `--card: #ffffff` - White cards
- `--foreground: #111827` - Dark text
- `--muted-foreground: #5b6472` - Gray text

**Accent Colors**:
- `--accent-teal: #0f766e` - Darker teal
- `--accent-violet: #5b53b8` - Darker violet
- `--success: #15803d` - Forest green
- `--warning: #b45309` - Dark amber
- `--danger: #dc2626` - Dark red

### 1.2 Typography System

**Font Families**:
- Primary: `Inter` - Clean, modern sans-serif
- Monospace: `JetBrains Mono` - For addresses, hashes, code

**Type Scale** (8pt base):
- Display: `48px / 700 / -0.02em` - Hero headings
- Heading 1: `36px / 700 / -0.01em` - Page titles
- Heading 2: `24px / 600 / normal` - Section titles
- Heading 3: `20px / 600 / normal` - Subsection titles
- Body Large: `16px / 400 / normal` - Primary body
- Body: `14px / 400 / normal` - Standard body
- Caption: `12px / 600 / 0.05em` - Labels, metadata
- Code: `14px / 400 / -0.01em` - Monospace data

**Font Features**:
- Monospace fonts use `font-feature-settings: "ss01", "zero"` for improved readability
- Antialiasing: `-webkit-font-smoothing: antialiased`

### 1.3 Spacing System (8pt Grid)

```
--space-1: 4px    (0.5 units)
--space-2: 8px    (1 unit)
--space-3: 12px   (1.5 units)
--space-4: 16px   (2 units)
--space-5: 20px   (2.5 units)
--space-6: 24px   (3 units)
--space-8: 32px   (4 units)
--space-10: 40px  (5 units)
--space-12: 48px  (6 units)
--space-16: 64px  (8 units)
--space-20: 80px  (10 units)
--space-24: 96px  (12 units)
```

### 1.4 Border Radius System

```
--radius-sm: 4px   - Small elements (badges, pills)
--radius-md: 6px   - Standard inputs, small buttons
--radius-lg: 8px   - Cards, panels (default)
--radius-xl: 12px  - Large cards, modals
--radius-2xl: 16px - Hero cards, feature sections
--radius-full: 9999px - Circular elements
```

### 1.5 Elevation & Shadow System

**Light Theme**:
- Level 1 (subtle): `0 1px 2px rgb(16 24 40 / 5%), 0 1px 3px rgb(16 24 40 / 6%)`
- Level 2 (cards): `0 4px 8px rgb(16 24 40 / 8%), 0 2px 4px rgb(16 24 40 / 6%)`
- Level 3 (lift): `0 8px 24px -12px rgb(16 24 40 / 25%)`

**Dark Theme**:
- Level 1: `0 4px 24px rgb(0 0 0 / 40%)`
- Level 2: `0 8px 32px rgb(0 0 0 / 50%)`
- Level 3: `0 12px 40px -12px rgb(0 0 0 / 60%)`

**Glow Effects** (for dark theme):
- Primary glow: `0 0 20px rgba(0, 217, 255, 0.3)`
- Success glow: `0 0 20px rgba(16, 185, 129, 0.3)`
- Danger glow: `0 0 20px rgba(239, 68, 68, 0.3)`

### 1.6 Motion & Animation Principles

**Duration Scale**:
- Instant: `100ms` - Hover state changes
- Fast: `200ms` - Button clicks, small transitions
- Base: `300ms` - Standard transitions
- Slow: `500ms` - Page transitions, complex animations
- Deliberate: `1000ms+` - Background animations, loading states

**Easing Functions**:
- Default: `cubic-bezier(0.4, 0, 0.2, 1)` - Smooth acceleration
- Bounce: `cubic-bezier(0.68, -0.55, 0.265, 1.55)` - Playful interactions
- Sharp: `cubic-bezier(0.4, 0, 1, 1)` - Quick exits

**Animation Guidelines**:
- Prefer `transform` and `opacity` for performance
- Use `will-change` sparingly for complex animations
- Provide `prefers-reduced-motion` alternatives
- Background animations should be subtle and not distract

### 1.7 Background Image System

Five strategic background images used across the platform:

1. **hero.jpg** - Blue network visualization
   - Usage: Landing page hero section
   - Effect: 35% opacity, screen blend, animated drift
   
2. **osint.jpg** - Blockchain circuit board
   - Usage: Features section, OSINT page header
   - Effect: 20% opacity, luminosity blend
   
3. **premium.jpg** - Ethereum in space
   - Usage: Demo section, premium billing cards
   - Effect: 30% opacity, screen blend
   
4. **auth.jpg** - Gold coins/crypto
   - Usage: Auth split-screen, pricing section
   - Effect: Split-screen with gradient overlay
   
5. **subtle.jpg** - Simple logo
   - Usage: Empty states, CTA sections, AI cards
   - Effect: 8% opacity, circular mask for empty states

---

## 2. COMPONENT LIBRARY

### 2.1 Buttons

#### Primary Button
```css
.btn-enterprise-primary {
  background: linear-gradient(135deg, #00d9ff, #00a3cc);
  color: #0a0e14;
  font-weight: 600;
  padding: 12px 32px;
  border-radius: 8px;
  box-shadow: 0 4px 16px rgba(0, 217, 255, 0.3);
  transition: all 0.3s ease;
}

.btn-enterprise-primary:hover {
  transform: translateY(-2px);
  box-shadow: 0 8px 24px rgba(0, 217, 255, 0.4);
}
```

**Variants**:
- Large: `padding: 16px 48px; font-size: 16px`
- Small: `padding: 8px 24px; font-size: 14px`
- With icon: Icon positioned left/right with 8px gap

#### Secondary Button
```css
.btn-enterprise-secondary {
  background: transparent;
  color: var(--color-primary);
  font-weight: 600;
  padding: 12px 32px;
  border: 2px solid var(--color-primary);
  border-radius: 8px;
  transition: all 0.3s ease;
}

.btn-enterprise-secondary:hover {
  background: rgba(0, 217, 255, 0.1);
  border-color: #00f2fe;
}
```

#### Ghost Button
- Transparent background
- Text color: `--muted-foreground`
- Hover: Background `rgba(255, 255, 255, 0.05)`

#### Destructive Button
- Background: `linear-gradient(135deg, #ef4444, #dc2626)`
- Glow on hover: `0 0 20px rgba(239, 68, 68, 0.4)`

### 2.2 Cards

#### Enterprise Card
```css
.card-enterprise {
  background: var(--color-card);
  border: 1px solid rgba(255, 255, 255, 0.1);
  border-radius: 12px;
  padding: 24px;
  box-shadow: 0 4px 24px rgba(0, 0, 0, 0.3);
  transition: all 0.3s cubic-bezier(0.4, 0, 0.2, 1);
}

.card-enterprise:hover {
  transform: translateY(-4px);
  box-shadow: 0 12px 40px -12px rgba(0, 217, 255, 0.25);
  border-color: rgba(0, 217, 255, 0.3);
}
```

**Structure**:
```
[Card]
  [Header] - Optional icon + title + action
  [Content] - Main content area
  [Footer] - Optional metadata/actions
```

#### Gradient Card (Premium Features)
```css
.card-gradient {
  background: linear-gradient(135deg, rgba(0, 217, 255, 0.1), rgba(124, 58, 237, 0.1));
  border: 1px solid rgba(0, 217, 255, 0.2);
  border-radius: 12px;
  padding: 24px;
  position: relative;
}

.card-gradient::before {
  content: '';
  position: absolute;
  top: 0;
  left: 0;
  right: 0;
  height: 1px;
  background: linear-gradient(90deg, transparent, rgba(0, 217, 255, 0.5), transparent);
}
```

#### Glass Card
```css
.glass-card {
  background: rgba(20, 25, 34, 0.6);
  backdrop-filter: blur(12px);
  -webkit-backdrop-filter: blur(12px);
  border: 1px solid rgba(255, 255, 255, 0.1);
  border-radius: 16px;
}
```

### 2.3 Form Elements

#### Input Field
- Base: `background: --muted-surface; border: 1px solid --border`
- Focus: `border-color: --primary; ring: 2px --primary with 40% opacity`
- Error: `border-color: --danger; ring: 2px --danger with 40% opacity`
- Height: `40px` (standard), `48px` (large)
- Padding: `12px 16px`

#### Select Dropdown
- Same as input styling
- Dropdown menu: Card with shadow-lift
- Options hover: `background: --muted-surface`
- Max height: `320px` with scroll

#### Checkbox/Radio
- Size: `20px × 20px`
- Checked: `background: --primary; border: none`
- Checkmark: White icon
- Focus ring: `2px --primary`

#### Switch/Toggle
- Track: `40px × 20px`, background `--muted`
- Thumb: `16px` circle
- Active: Track becomes `--primary`

### 2.4 Risk Indicators

#### Risk Badge
```css
.risk-badge-critical {
  background: linear-gradient(135deg, #ef4444, #dc2626);
  color: white;
  padding: 6px 16px;
  border-radius: 20px;
  font-size: 12px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.05em;
  box-shadow: 0 4px 12px rgba(239, 68, 68, 0.3);
}
```

**Risk Levels**:
- Critical (90-100): Red gradient `#ef4444 → #dc2626`
- High (70-89): Amber gradient `#f59e0b → #d97706`
- Medium (40-69): Blue gradient `#3b82f6 → #2563eb`
- Low (0-39): Green gradient `#10b981 → #059669`

#### Circular Risk Gauge
- SVG circle with gradient stroke
- Size: `200px` for main display, `80px` for cards
- Animated on load: 1s duration
- Center displays score + label

### 2.5 Data Display Components

#### Stat Card
```css
.stat-card {
  background: var(--color-card);
  border: 1px solid var(--color-border);
  border-radius: 12px;
  padding: 20px;
  text-align: center;
}

.stat-value {
  font-size: 36px;
  font-weight: 700;
  color: var(--color-primary);
  font-family: var(--font-mono);
}

.stat-label {
  font-size: 14px;
  color: var(--color-muted-foreground);
  margin-top: 8px;
  text-transform: uppercase;
  letter-spacing: 0.05em;
}
```

#### Data Table
- Header: `background: --muted-surface; font-weight: 600; padding: 12px 16px`
- Row: `border-bottom: 1px solid --border; padding: 12px 16px`
- Row hover: `background: --muted-surface; cursor: pointer`
- Alternating rows: Optional subtle background difference
- Sticky header on scroll
- Sort indicators: Arrow icons in headers

#### Timeline
- Vertical line: `2px solid --border` on left
- Events: Cards connected to line with dot
- Dots: `12px` circles, color based on event type
- Latest at top, oldest at bottom

### 2.6 Navigation Components

#### Top Navigation Bar
- Height: `64px`
- Background: `--surface` with blur
- Border bottom: `1px solid --border`
- Contents: Logo + Search + User menu
- Sticky on scroll with shadow

#### Sidebar Navigation
- Width: `240px` (collapsed: `64px`)
- Background: `--surface`
- Border right: `1px solid --border`
- Items: Icon + label, hover background `--muted-surface`
- Active: Primary color background with glow
- Collapsible with animation

#### Breadcrumbs
- Color: `--muted-foreground`
- Separator: `/` or chevron icon
- Hover: `--foreground`
- Last item: `--foreground` (active)

### 2.7 Feedback Components

#### Toast Notification
- Position: Top right, stacked
- Width: `360px`
- Background: `--card` with shadow-lift
- Border left: `4px` colored by type
- Icon + message + close button
- Auto-dismiss after 5s
- Slide in/out animation

#### Loading Skeleton
- Background: `--muted-surface`
- Shimmer animation: Gradient sweep
- Match target component dimensions
- Accessible: `aria-busy="true"`

#### Empty State
- Centered content
- Icon: `64px` in `--muted-foreground`
- Heading + description
- CTA button below
- Background: Subtle circular mask image

#### Progress Bar
- Height: `4px` for subtle, `8px` for prominent
- Track: `--muted`
- Fill: Gradient `--gradient-primary`
- Animated fill with transition

### 2.8 Modal & Overlays

#### Modal Dialog
- Backdrop: `rgba(0, 0, 0, 0.7)` with blur
- Container: Card with shadow-lift
- Max width: `640px` (small), `896px` (large)
- Padding: `24px`
- Close button: Top right ghost button
- Animation: Fade + scale

#### Drawer (Slide-in Panel)
- From right/left side
- Width: `400px` (narrow), `640px` (wide)
- Full height
- Background: `--surface`
- Overlay backdrop
- Slide animation

#### Tooltip
- Background: `--popover`
- Max width: `240px`
- Padding: `8px 12px`
- Arrow pointer
- Delay: 200ms
- Shadow: subtle

---

## 3. PAGE-BY-PAGE LAYOUTS

### 3.1 Landing Page (index.tsx)

#### Hero Section
```
[Full viewport height]
  [Background: bg-hero-visible with animated network]
  [Content Layer]
    [Logo + Nav] - Transparent with blur
    [Heading] - Display text "Blockchain Intelligence at Scale"
    [Subheading] - Body large, muted
    [CTA Row] - Primary "Start Free Trial" + Secondary "Watch Demo"
    [Trust Badges] - Logo grid of partners/certifications
    [Scroll Indicator] - Animated arrow
```

**Background Treatment**:
- Use `hero.jpg` with 35% opacity
- Animated drift: 20s linear infinite
- Radial gradient overlay for text contrast
- Subtle particle effect with CSS (optional)

#### Features Grid Section
```
[Background: bg-features with osint.jpg]
[Container: max-w-7xl mx-auto]
  [Section Header]
    [Eyebrow] - "PLATFORM CAPABILITIES"
    [Title] - Heading 1
    [Description] - Body text
  
  [Feature Grid] - 3 columns, 2 rows
    [Feature Card] × 6
      [Icon Container] - Gradient background
      [Icon] - Lucide icon 24px
      [Title] - Heading 3
      [Description] - Body text
      [Link] - "Learn more →"
```

**Features to Highlight**:
1. Multi-Chain Analysis (Ethereum, Bitcoin, Polygon)
2. Risk Scoring Engine (ML-powered 0-100)
3. OSINT Database (Dark web entities)
4. Pattern Detection (Mixers, peel chains)
5. Real-Time Alerts (Configurable thresholds)
6. PDF Reports (Professional export)

#### Demo Section
```
[Background: bg-demo with premium.jpg]
[Container: max-w-7xl mx-auto]
  [Two-Column Layout]
    [Left: Interactive Demo]
      [Input] - "Enter wallet address to try"
      [Live Preview] - Mini analysis result
      [Animated Graph] - D3.js force graph
    
    [Right: Feature List]
      [Stat Grid] - 4 stats in 2×2
        [Stat Card] × 4
          [Value] - Large monospace number
          [Label] - Caption text
          [Trend] - Optional +/- indicator
```

#### Pricing Section
```
[Background: bg-pricing with auth.jpg]
[Container: max-w-7xl mx-auto]
  [Section Header] - Centered
  
  [Pricing Grid] - 3 columns
    [Pricing Card] × 3
      [Badge] - "Most Popular" for middle tier
      [Plan Name] - Heading 2
      [Price] - Display text + "/mo"
      [Description] - Body text
      [Feature List] - Checkmarks
      [CTA Button] - Primary or secondary
```

**Tiers**:
- Starter: $99/mo - Basic features
- Professional: $299/mo - Full features (highlight)
- Enterprise: Custom - White-glove support

#### Social Proof Section
```
[Background: --surface]
[Container: max-w-7xl mx-auto]
  [Testimonial Carousel]
    [Testimonial Card]
      [Quote] - Body large in quotes
      [Author Info]
        [Avatar] - 48px circle
        [Name] - Heading 3
        [Title] - Caption, muted
  
  [Logo Cloud] - 8-12 client logos, grayscale
```

#### CTA Section
```
[Background: bg-cta with subtle.jpg]
[Container: max-w-4xl mx-auto, text-center]
  [Heading] - Display text
  [Description] - Body large
  [Button Row] - Primary + Secondary
  [Legal Text] - Caption, muted
```

#### Footer
```
[Background: --surface]
[Border-top: --border]
[Container: max-w-7xl mx-auto]
  [Four-Column Grid]
    [Column 1: Brand]
      [Logo]
      [Tagline]
      [Social Links]
    
    [Columns 2-4: Link Groups]
      [Heading] - Caption
      [Links] × 5 - Body text
  
  [Bottom Bar]
    [Copyright] - Caption
    [Legal Links] - Privacy, Terms
```

### 3.2 Authentication Pages (login.tsx, signup.tsx)

#### Split-Screen Layout
```
[Full viewport]
  [Left: 50%] - Hidden on mobile
    [Background: bg-auth-split full opacity]
    [Overlay: Teal gradient 85% → 40%]
    [Content Layer]
      [Logo] - Large, white
      [Heading] - Display, white
      [Features List] - Checkmarks, white text
  
  [Right: 50%] - Full width on mobile
    [Background: --background]
    [Form Container: max-w-md mx-auto]
      [Form Header]
        [Title] - Heading 1
        [Subtitle] - Body, muted
      
      [Form Fields]
        [Email Input]
        [Password Input]
        [Remember Me Checkbox]
        [Submit Button] - Primary, full width
        [Divider] - "or"
        [OAuth Buttons] - Google, GitHub
      
      [Footer Links]
        [Switch Form] - "Don't have account? Sign up"
        [Forgot Password]
```

**Mobile Behavior**:
- Left panel hidden below 768px
- Form container takes full width with padding
- Logo appears at top of form

### 3.3 Dashboard (_authenticated/route.tsx)

#### Layout Structure
```
[Sidebar: 240px] - Collapsible
  [Logo + Collapse Button]
  [Nav Items] × 6-8
  [Bottom: User Menu + Settings]

[Main Content Area]
  [Top Bar: 64px]
    [Search Bar] - Global search
    [Right: Notifications + Avatar]
  
  [Content: Scrollable]
    [Page Content]
```

#### Dashboard Content
```
[Container: max-w-7xl mx-auto]
  [Hero Banner] - Optional gradient card with CTA
  
  [Stats Row]
    [Stat Card] × 4
      [Icon] - 24px, primary color
      [Value] - Large monospace
      [Label] - Caption
      [Trend] - Small chart or +/- indicator
  
  [Two-Column Grid]
    [Left: 66%]
      [Recent Analyses Card]
        [Header] - Title + "View all" link
        [Analysis List] × 5
          [Analysis Item]
            [Wallet Icon] - Chain logo
            [Details]
              [Address] - Truncated monospace
              [Risk Badge] - Colored pill
              [Timestamp] - Relative time
            [Action] - "View report" button
    
    [Right: 33%]
      [Quick Actions Card]
        [Action Button] × 3
          [Icon] - 32px
          [Label] - Heading 3
          [Description] - Caption
      
      [Alerts Summary Card]
        [Alert Count] - Large number
        [Alert List] × 3 - Recent alerts
```

### 3.4 Analysis Page (_authenticated/analyze.tsx)

```
[Container: max-w-4xl mx-auto]
  [Hero Section]
    [Icon] - Large magnifying glass
    [Title] - Heading 1 "Analyze Wallet"
    [Description] - Body text
  
  [Analysis Form Card]
    [Chain Selector] - Radio group or tabs
      [Ethereum] [Bitcoin] [Polygon]
    
    [Address Input] - Large text input
      [Validation] - Real-time format check
      [Paste Button] - Convenience
    
    [Options Accordion] - Optional settings
      [Depth Slider] - Transaction depth
      [Date Range Picker]
      [Toggle Options] - OSINT, patterns
    
    [Submit Button] - Primary, large, full width
      [Loading State] - Spinner + text
  
  [Recent Searches] - Below form
    [Search Item] × 5 - Quick re-analyze
```

### 3.5 Results Page (_authenticated/results.$id.tsx)

#### Hero Section
```
[Full-width banner with subtle background]
  [Container: max-w-7xl]
    [Breadcrumbs]
    [Title Row]
      [Wallet Address] - Heading 1, monospace
      [Copy Button] - Ghost
      [Chain Badge] - Logo + name
    
    [Metadata Row]
      [Analyzed Date] - Caption
      [Analysis ID] - Caption, monospace
      [Export Button] - Secondary
```

#### Risk Overview Section
```
[Container: max-w-7xl]
  [Grid: 3 columns]
    [Column 1: Risk Gauge]
      [Circular Progress] - 200px, animated
        [Score] - Display text center
        [Label] - "Risk Score"
      [Risk Badge] - Below gauge
    
    [Column 2: Key Metrics]
      [Metric Row] × 4
        [Label] - Caption
        [Value] - Heading 3, monospace
    
    [Column 3: Summary Card]
      [Title] - "AI Analysis"
      [Icon] - Sparkles
      [Text] - AI-generated summary
      [Confidence] - Progress bar
```

#### Transaction Graph Section
```
[Full-width card]
  [Header]
    [Title] - "Transaction Flow"
    [Controls]
      [Zoom Controls]
      [Reset View]
      [Fullscreen Toggle]
  
  [Graph Container] - 800px height
    [D3 Force Graph]
      [Nodes] - Circles sized by value
      [Edges] - Lines with arrows
      [Colors] - Risk-based gradient
      [Hover Tooltip] - Node details
      [Click] - Expand node details
  
  [Legend] - Bottom overlay
    [Color Scale] - Risk gradient
    [Node Types] - Icons + labels
```

#### Timeline Section
```
[Container: max-w-7xl]
  [Card]
    [Header] - "Transaction Timeline"
    [Timeline Container]
      [Timeline Item] × N (virtualized)
        [Dot] - 12px circle, colored by type
        [Line] - Vertical connector
        [Card] - Transaction details
          [Hash] - Monospace, truncated
          [Amount] - Large, formatted
          [From/To] - Addresses
          [Timestamp] - Relative + absolute
          [Risk Indicator] - Colored dot
```

#### OSINT Matches Section
```
[Container: max-w-7xl]
  [Card]
    [Header] - "OSINT Database Matches"
    [Match Count] - Badge
    
    [Match Grid] - 2 columns
      [Match Card] × N
        [Header]
          [Entity Icon] - Based on type
          [Entity Name] - Heading 3
          [Match Score] - Percentage badge
        
        [Details]
          [Type] - Exchange, darknet, mixer
          [Risk Level] - Colored badge
          [Source] - OSINT database name
          [Last Seen] - Timestamp
        
        [Description] - Truncated text
        [Action] - "View full details" link
```

#### Pattern Detection Section
```
[Container: max-w-7xl]
  [Card]
    [Header] - "Detected Patterns"
    
    [Pattern Grid] - 3 columns
      [Pattern Card] × N
        [Icon] - Based on pattern type
        [Pattern Name] - Heading 3
        [Confidence] - Progress bar + percentage
        [Description] - Body text
        [Instances] - Count badge
        [Action] - "View instances" link
```

**Pattern Types**:
- Peel Chain (sequential transfers)
- Mixer Usage (coin mixing service)
- Dusting Attack (small amounts)
- Round Trip (circular flow)

#### Export Section
```
[Container: max-w-7xl]
  [Card: Gradient background]
    [Icon] - Download
    [Title] - "Export Report"
    [Description] - Available formats
    [Button Row]
      [PDF Export] - Primary
      [JSON Export] - Secondary
      [CSV Export] - Secondary
```

### 3.6 OSINT Database Page (_authenticated/osint.tsx)

#### Hero Banner
```
[Full-width with bg-osint-header]
  [Container: max-w-7xl]
    [Title] - Display text "OSINT Database"
    [Description] - Body large
    [Stats Row]
      [Stat] × 3
        [Value] - Large monospace
        [Label] - Caption
```

#### Search & Filter Bar
```
[Sticky card below hero]
  [Search Input] - Full-text search
    [Icon] - Magnifying glass
    [Clear Button]
  
  [Filter Row]
    [Entity Type] - Multi-select dropdown
    [Risk Level] - Multi-select
    [Source] - Multi-select
    [Date Range] - Date picker
    [Active Filters] - Pill badges with X
    [Clear All] - Link
```

#### Data Table
```
[Container: max-w-7xl]
  [Card]
    [Table]
      [Header Row] - Sticky on scroll
        [Columns] × 7
          - Entity Name (sortable)
          - Type (filterable)
          - Risk Level (sortable)
          - Associated Addresses (count)
          - Source
          - Last Updated (sortable)
          - Actions
      
      [Body Rows] × N (paginated)
        [Row]
          [Cell: Entity Name]
            [Icon] - Entity type
            [Name] - Heading 3
            [Tags] - Small badges
          
          [Cell: Type] - Badge
          [Cell: Risk] - Colored badge + score
          [Cell: Addresses] - Count + preview
          [Cell: Source] - Text + icon
          [Cell: Date] - Relative time
          [Cell: Actions]
            [View Button] - Ghost
            [Menu] - More options
    
    [Footer]
      [Pagination]
        [Page Info] - "1-25 of 1,234"
        [Page Controls] - Prev/Next buttons
        [Page Size] - Dropdown
```

#### Entity Detail Modal
```
[Modal: Large 896px]
  [Header]
    [Entity Name] - Heading 1
    [Type Badge] - Colored
    [Risk Badge] - Large
    [Close Button]
  
  [Content: Tabs]
    [Tab: Overview]
      [Details Grid] - Key-value pairs
      [Description] - Full text
      [Tags] - Badge list
    
    [Tab: Associated Addresses (N)]
      [Address List]
        [Address Item] × N
          [Address] - Monospace
          [Chain] - Logo badge
          [Last Activity] - Timestamp
          [Analyze Button] - Link to analysis
    
    [Tab: Activity History]
      [Timeline] - Historical events
    
    [Tab: Sources]
      [Source List] - Attribution
```

### 3.7 Alerts Page (_authenticated/alerts.tsx)

```
[Container: max-w-7xl]
  [Hero Section]
    [Title] - "Alerts & Monitoring"
    [Action] - "Create Alert" button
  
  [Stats Row]
    [Stat Card] × 4
      [Active Alerts] - Count
      [Triggered Today] - Count
      [Critical] - Count
      [Paused] - Count
  
  [Alert List Card]
    [Header]
      [Tabs] - All / Active / Triggered / Paused
      [Sort] - Dropdown
    
    [Alert Item] × N
      [Status Icon] - Colored dot + animation
      [Details]
        [Alert Name] - Heading 3
        [Condition] - Body text
        [Wallet] - Monospace badge
        [Last Triggered] - Timestamp or "Never"
      [Badge] - Priority/severity
      [Actions]
        [Toggle] - Enable/disable switch
        [Edit] - Button
        [Menu] - More options
```

### 3.8 Settings Pages (_authenticated/settings/*)

#### Layout
```
[Container: max-w-6xl]
  [Two-Column Layout]
    [Left: Sidebar Menu (240px)]
      [Section Groups]
        [Group: Account]
          [Profile]
          [Security]
          [Billing]
        
        [Group: Application]
          [Notifications]
          [API Keys]
          [Preferences]
        
        [Group: Organization]
          [Team]
          [Usage]
    
    [Right: Content Area]
      [Current Settings Panel]
```

#### Profile Settings
```
[Card]
  [Header] - "Profile Settings"
  
  [Avatar Section]
    [Avatar Preview] - 96px
    [Upload Button]
    [Remove Button]
  
  [Form Fields]
    [Full Name]
    [Email] - Disabled, shows verified badge
    [Company]
    [Role]
  
  [Actions]
    [Save Changes] - Primary
    [Cancel] - Secondary
```

#### Security Settings
```
[Card]
  [Header] - "Security"
  
  [Password Section]
    [Current Password]
    [New Password]
    [Confirm Password]
    [Change Password Button]
  
  [Two-Factor Section]
    [Status Badge] - Enabled/disabled
    [Description]
    [Enable/Disable Button]
    [Recovery Codes] - View/download
  
  [Sessions Section]
    [Active Sessions List]
      [Session Item] × N
        [Device] - Name + icon
        [Location] - City, country
        [IP Address]
        [Last Active]
        [Revoke Button]
```

---

## 4. RESPONSIVE DESIGN

### 4.1 Breakpoints

```
xs: 0px      - Mobile portrait
sm: 640px    - Mobile landscape
md: 768px    - Tablet portrait
lg: 1024px   - Tablet landscape / small desktop
xl: 1280px   - Desktop
2xl: 1536px  - Large desktop
```

### 4.2 Mobile-First Approach

**Base Styles** (xs):
- Single column layouts
- Sidebar hidden, mobile menu overlay
- Full-width cards with reduced padding
- Simplified navigation (hamburger menu)
- Touch-friendly tap targets (min 44px)
- Reduced font sizes (body: 14px → 16px for readability)

**Tablet** (md):
- Two-column layouts for data density
- Sidebar can appear as slide-in drawer
- Larger cards with normal padding
- Horizontal navigation options

**Desktop** (lg+):
- Three-column layouts
- Persistent sidebar navigation
- Full component complexity
- Hover states and tooltips
- Larger interactive elements

### 4.3 Touch Optimization

- Minimum tap target: `44px × 44px`
- Increased padding for form inputs on mobile
- Swipe gestures for carousels and drawers
- Pull-to-refresh on mobile lists
- Large, thumb-friendly bottom navigation
- No hover-dependent functionality

### 4.4 Performance Considerations

- Lazy load images below fold
- Virtual scrolling for long lists (react-virtual)
- Debounced search inputs (300ms)
- Optimize bundle size: code splitting by route
- Serve responsive images (srcset)
- Preload critical fonts
- Use CSS containment for cards

---

## 5. INTERACTION PATTERNS

### 5.1 Hover Effects

**Cards**:
- Transform: `translateY(-4px)` - Lift on hover
- Shadow: Increase elevation
- Border: Brighten to primary color with glow
- Timing: `300ms cubic-bezier(0.4, 0, 0.2, 1)`

**Buttons**:
- Transform: `translateY(-2px)` - Subtle lift
- Shadow: Increase glow intensity
- Scale: `scale(1.02)` for primary actions
- Timing: `200ms ease`

**Links**:
- Color: Transition to `--primary`
- Underline: Slide in from left
- Timing: `150ms ease`

**Images**:
- Scale: `scale(1.05)` within container
- Overlay: Fade in gradient overlay
- Timing: `500ms ease`

### 5.2 Click Feedback

**Buttons**:
- Scale: `scale(0.98)` on active
- Opacity: `0.9`
- Ripple effect (optional): Expand circle from click point

**Cards**:
- Scale: `scale(0.99)`
- Brief highlight overlay

**Icons**:
- Scale: `scale(0.9)` then bounce back
- Rotation: 360° for refresh actions

### 5.3 Loading States

**Skeleton Screens**:
- Replace content before load
- Shimmer animation: Gradient sweep left to right
- Match component dimensions and structure
- Duration: Show until data loads (no minimum time)

**Spinners**:
- Size: `24px` (inline), `48px` (page-level)
- Color: `--primary`
- Position: Center of container
- With text: "Loading..." below

**Progress Indicators**:
- Linear bar at top of viewport for page transitions
- Circular progress for specific operations
- Percentage display for file uploads

**Button Loading**:
- Replace text with spinner
- Disable interaction
- Maintain button width to prevent layout shift

### 5.4 Transitions

**Page Transitions**:
- Fade: `opacity 0 → 1` over 300ms
- Optional: Slight vertical slide `translateY(20px)` → 0

**Modal Entry**:
- Backdrop: Fade in `opacity 0 → 1` over 200ms
- Content: Scale `scale(0.95) → 1` + fade over 300ms

**Drawer Entry**:
- Slide from side: `translateX(100%) → 0` over 300ms
- Backdrop: Fade in over 200ms

**Accordion**:
- Height: Animate from 0 to auto (use max-height)
- Icon rotation: 0deg → 180deg
- Duration: 300ms ease

**Toast Notifications**:
- Entry: Slide from right + fade over 200ms
- Exit: Slide right + fade over 150ms

### 5.5 Scroll Effects

**Parallax Backgrounds**:
- Background moves slower than content (`transform: translateY`)
- Subtle: 0.5x scroll speed
- Smooth: `will-change: transform`

**Fade-in on Scroll**:
- Observer API to detect viewport entry
- Fade + slide up animation
- Stagger delays for lists (50ms increments)

**Sticky Headers**:
- Top bar becomes sticky on scroll
- Add shadow on scroll
- Compact height (64px → 56px)

**Infinite Scroll**:
- Detect bottom threshold (200px from end)
- Load next page
- Show loading indicator at bottom

---

## 6. DATA VISUALIZATION

### 6.1 Transaction Graph (D3.js)

**Implementation**:
- Force-directed graph with `d3-force`
- Nodes: Wallets (sized by transaction volume)
- Edges: Transactions (opacity by value)
- Colors: Risk-based gradient (green → yellow → red)

**Interactions**:
- Zoom: Mouse wheel or pinch gesture
- Pan: Click and drag
- Hover: Highlight node + show tooltip
- Click: Expand node details in side panel
- Double-click: Center and zoom to node

**Optimization**:
- Canvas rendering for 1000+ nodes
- Level-of-detail: Hide labels when zoomed out
- Limit visible edges: Only show top N by value
- Debounced force simulation updates

### 6.2 Risk Score Gauge (SVG)

**Design**:
- Circular progress ring
- Gradient stroke: Risk-based colors
- Size: 200px (main), 120px (card), 80px (list)
- Animated on load: Counter + stroke-dasharray

**Elements**:
- Background circle: `--muted`
- Progress arc: Colored gradient
- Center content: Score (large) + label (caption)
- Shadow: Colored glow matching risk level

### 6.3 Charts (Recharts)

#### Line Chart (Temporal Trends)
- X-axis: Time (formatted dates)
- Y-axis: Metric (formatted numbers)
- Line: Gradient stroke, primary color
- Area: Optional gradient fill
- Tooltip: Custom styled card
- Grid: Subtle `--border` color

#### Bar Chart (Comparisons)
- Vertical bars with gradient fill
- X-axis: Categories
- Y-axis: Values
- Hover: Brighten color
- Tooltip: Show exact value

#### Pie/Donut Chart (Distributions)
- Donut for better readability
- Risk-based color segments
- Center label: Total count
- Legend: Below or right
- Hover: Expand segment slightly

### 6.4 Heatmaps

**Activity Heatmap**:
- Grid: Days × Hours
- Color: Gradient by activity intensity
- Tooltip: Show count and timestamp
- Used for: Transaction patterns

### 6.5 Mini Sparklines

**Usage**: Inline trend indicators in tables/cards
- Dimensions: `80px × 24px`
- No axes or labels
- Line chart showing last N data points
- Color: `--primary` or risk-based
- Subtle: Low opacity background

---

## 7. ACCESSIBILITY

### 7.1 Color Contrast

**WCAG AA Compliance** (minimum):
- Normal text: 4.5:1 contrast ratio
- Large text (18px+): 3:1 contrast ratio
- UI components: 3:1 contrast ratio

**Risk Indicators**:
- Don't rely solely on color
- Include icons or text labels
- Use patterns/textures as backup

### 7.2 Keyboard Navigation

**Focus Indicators**:
- Visible focus ring: `2px solid --ring`
- Offset: `2px`
- High contrast: Use `--primary` color
- Never remove focus styles

**Tab Order**:
- Logical sequence top-to-bottom, left-to-right
- Skip links: "Skip to main content"
- Modal/drawer: Trap focus within
- Restore focus on close

**Keyboard Shortcuts**:
- `/` - Focus global search
- `Escape` - Close modal/drawer
- Arrow keys - Navigate lists/menus
- `Enter`/`Space` - Activate buttons

### 7.3 Screen Reader Support

**Semantic HTML**:
- Use proper heading hierarchy (h1 → h6)
- Landmark roles: header, nav, main, aside, footer
- Lists for navigation and grouped items
- Tables for tabular data

**ARIA Attributes**:
- `aria-label` for icon-only buttons
- `aria-labelledby` / `aria-describedby` for relationships
- `aria-expanded` for accordions
- `aria-live` for dynamic updates (toasts, alerts)
- `aria-busy` for loading states
- `aria-hidden` for decorative elements

**Alt Text**:
- Descriptive for informational images
- Empty (`alt=""`) for decorative images
- Chart descriptions for data visualizations

### 7.4 Motion Preferences

**Respect `prefers-reduced-motion`**:
```css
@media (prefers-reduced-motion: reduce) {
  * {
    animation-duration: 0.01ms !important;
    animation-iteration-count: 1 !important;
    transition-duration: 0.01ms !important;
  }
}
```

### 7.5 Form Accessibility

**Labels**:
- Visible labels for all inputs
- Associated with `for` / `id` or nested
- Required indicator: `*` or "(required)" text

**Errors**:
- `aria-invalid="true"` on error
- `aria-describedby` pointing to error message
- Visible error text below input
- Don't rely on color alone

**Autocomplete**:
- Use `autocomplete` attributes
- Email: `autocomplete="email"`
- Password: `autocomplete="current-password"`

---

## 8. PERFORMANCE OPTIMIZATION

### 8.1 Bundle Size

**Code Splitting**:
- Route-based splitting (TanStack Router automatic)
- Lazy load heavy components (charts, graphs)
- Dynamic imports for modals/drawers

**Tree Shaking**:
- Import only needed components: `import { Button } from '@/components/ui/button'`
- Avoid barrel exports in large libraries

**Dependencies**:
- Prefer lighter alternatives (date-fns over moment)
- Use subpath imports: `recharts/es6`
- Consider removing unused Radix components

### 8.2 Image Optimization

**Formats**:
- WebP for photos (fallback to JPEG)
- SVG for icons and logos
- PNG only when transparency required

**Responsive Images**:
```html
<img
  src="hero-1280.webp"
  srcset="hero-640.webp 640w, hero-1280.webp 1280w, hero-1920.webp 1920w"
  sizes="100vw"
  alt="..."
/>
```

**Lazy Loading**:
- Use `loading="lazy"` for below-fold images
- Intersection Observer for custom lazy loading
- Blur-up placeholder technique

### 8.3 Rendering Performance

**Virtual Scrolling**:
- Use `@tanstack/react-virtual` for long lists (100+ items)
- Render only visible rows + buffer
- Applies to: Transaction timeline, OSINT table

**Debouncing**:
- Search inputs: 300ms debounce
- Resize handlers: 150ms debounce
- API calls: Prevent duplicate requests

**Memoization**:
- Use `React.memo` for expensive components
- `useMemo` for complex calculations
- `useCallback` for stable function references

**CSS Performance**:
- Avoid expensive properties: `box-shadow`, `filter`
- Use `transform` and `opacity` for animations
- `will-change` for known animations (sparingly)

### 8.4 API Optimization

**Caching**:
- TanStack Query: 5-minute stale time for static data
- Aggressive caching for OSINT database
- Invalidate on mutations

**Pagination**:
- Default page size: 25 items
- Max page size: 100 items
- Cursor-based for real-time data

**Prefetching**:
- Prefetch likely next page on hover
- Preload critical routes (dashboard)
- Background fetch for autocomplete

---

## 9. DARK MODE STRATEGY

### 9.1 Default Theme

**Auto-detect**:
```typescript
const defaultTheme = window.matchMedia('(prefers-color-scheme: dark)').matches 
  ? 'dark' 
  : 'light';
```

**User Override**:
- Stored in localStorage: `theme` key
- Toggle in header (sun/moon icon)
- Remember preference across sessions

### 9.2 Theme Switching

**Implementation**:
- Add/remove `.dark` class on `<html>` element
- CSS variables cascade down
- Smooth transition: `transition: background-color 0.3s ease;`

**Avoid Flash**:
- Inject theme script in `<head>` before render
- Read localStorage synchronously
- Apply class immediately

### 9.3 Dark Theme Considerations

**Colors**:
- Avoid pure black (#000000) - use #0a0e14
- Reduce contrast for large areas
- Increase saturation for accent colors
- Use colored shadows/glows

**Images**:
- Reduce opacity of light images (20-30%)
- Invert logos if needed
- Adjust blend modes

**Text**:
- Primary: #e2e8f0 (not pure white)
- Secondary: #94a3b8 (higher contrast than light mode)
- Avoid pure white text (too harsh)

---

## 10. BROWSER SUPPORT

### 10.1 Target Browsers

**Desktop**:
- Chrome 90+ (primary)
- Firefox 88+
- Safari 14+
- Edge 90+

**Mobile**:
- Chrome Android 90+
- Safari iOS 14+
- Samsung Internet 14+

### 10.2 Fallbacks

**CSS**:
- Flexbox: Full support (no fallback needed)
- Grid: Full support (no fallback needed)
- CSS Variables: Full support (no fallback needed)
- Backdrop filter: Fallback to solid background

**JavaScript**:
- ES2020 features: Transpile with Vite
- Optional chaining: Native support
- Nullish coalescing: Native support

---

## 11. TESTING STRATEGY

### 11.1 Visual Regression

- Capture screenshots of all pages/states
- Compare against baseline on changes
- Tools: Playwright, Chromatic
- Focus on responsive breakpoints

### 11.2 Accessibility Testing

- Automated: axe-core via vitest
- Manual: Screen reader testing (NVDA, JAWS, VoiceOver)
- Keyboard navigation audit
- Color contrast verification

### 11.3 Performance Testing

- Lighthouse CI in GitHub Actions
- Core Web Vitals monitoring
- Bundle size limits: Max 500KB gzipped
- First Contentful Paint < 1.5s

### 11.4 Cross-Browser Testing

- BrowserStack for real device testing
- Focus on critical flows:
  - Authentication
  - Analysis submission
  - Results viewing
  - Report export

---

## 12. IMPLEMENTATION PRIORITIES

### Phase 1: Foundation (Week 1-2)
1. Design system tokens in CSS variables
2. Component library: Buttons, Cards, Forms
3. Layout components: Sidebar, TopBar, Container
4. Dark theme implementation

### Phase 2: Core Pages (Week 3-4)
1. Landing page with background treatments
2. Authentication pages (split-screen)
3. Dashboard layout and navigation
4. Analysis page form

### Phase 3: Data Display (Week 5-6)
1. Results page hero and risk gauge
2. Transaction graph visualization (D3.js)
3. Timeline component
4. OSINT matches display

### Phase 4: Enhancement (Week 7-8)
1. Charts and mini visualizations
2. OSINT database table and filters
3. Alerts page
4. Settings pages

### Phase 5: Polish (Week 9-10)
1. Micro-interactions and animations
2. Loading states and skeletons
3. Empty states
4. Responsive optimizations
5. Accessibility audit and fixes
6. Performance optimization

---

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system—essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: Visual Consistency

*For any* component instance, the styling MUST consistently use design system tokens (CSS variables) rather than hardcoded values, ensuring theme switching works correctly across all states.

### Property 2: Responsive Behavior

*For any* viewport width, the layout MUST remain functional and readable, with no horizontal scrolling and all interactive elements remaining accessible (minimum 44px tap target on mobile).

### Property 3: Color Contrast Accessibility

*For all* text-background combinations, the contrast ratio MUST meet or exceed WCAG AA standards (4.5:1 for normal text, 3:1 for large text), ensuring readability for users with visual impairments.

### Property 4: Keyboard Navigation Completeness

*For any* interactive element or page state, all functionality MUST be accessible via keyboard navigation alone, with visible focus indicators and logical tab order.

### Property 5: Loading State Coverage

*For any* asynchronous operation, a loading state MUST be displayed, preventing layout shift and providing user feedback during data fetching or processing.

### Property 6: Animation Performance

*For all* animations and transitions, GPU-accelerated properties (transform, opacity) MUST be used preferentially, and `prefers-reduced-motion` MUST disable non-essential motion.

### Property 7: Dark Mode Completeness

*For any* UI element, both light and dark theme variants MUST be defined with appropriate color tokens, ensuring no visual breakage when theme is toggled.

### Property 8: Background Image Placement

*For each* of the five background images, there MUST be exactly one designated usage location with proper opacity, blend mode, and overlay treatment defined in CSS.

### Property 9: Component State Consistency

*For any* interactive component (button, card, input), all defined states (default, hover, active, focus, disabled) MUST have explicit styles that follow the design system patterns.

### Property 10: Icon-Text Pairing

*For all* icon-only buttons or actions, an appropriate `aria-label` or visible tooltip MUST be present to ensure screen reader users understand the function.

---

## Appendix A: Component Checklist

### Buttons
- [ ] Primary variant with gradient
- [ ] Secondary variant with border
- [ ] Ghost variant
- [ ] Destructive variant
- [ ] Loading state (spinner)
- [ ] Disabled state
- [ ] Icon-only variant
- [ ] Size variants (sm, md, lg)

### Cards
- [ ] Enterprise card with hover lift
- [ ] Gradient card (premium)
- [ ] Glass card with backdrop blur
- [ ] Stat card
- [ ] Feature card with icon
- [ ] Pricing card
- [ ] Empty state card

### Forms
- [ ] Text input with validation
- [ ] Select dropdown
- [ ] Checkbox
- [ ] Radio group
- [ ] Switch/toggle
- [ ] Date picker
- [ ] Multi-select
- [ ] Form error display

### Navigation
- [ ] Sidebar with collapse
- [ ] Top navigation bar
- [ ] Breadcrumbs
- [ ] Tabs
- [ ] Pagination
- [ ] Mobile menu overlay

### Feedback
- [ ] Toast notifications
- [ ] Loading skeletons
- [ ] Progress bar
- [ ] Spinner
- [ ] Empty states
- [ ] Error states

### Data Display
- [ ] Data table with sorting
- [ ] Timeline vertical
- [ ] Risk gauge circular
- [ ] Badge variants
- [ ] Stat display
- [ ] Sparkline charts

### Overlays
- [ ] Modal dialog
- [ ] Drawer (slide-in)
- [ ] Tooltip
- [ ] Popover
- [ ] Alert dialog

### Visualizations
- [ ] D3 force graph
- [ ] Line chart (Recharts)
- [ ] Bar chart
- [ ] Donut chart
- [ ] Heatmap

---

## Appendix B: Design System File Structure

```
src/
├── styles.css                    # Main design system CSS
├── components/
│   ├── ui/                       # shadcn/ui base components
│   │   ├── button.tsx
│   │   ├── card.tsx
│   │   ├── input.tsx
│   │   └── ...
│   ├── enterprise/               # Custom enterprise components
│   │   ├── RiskGauge.tsx
│   │   ├── TransactionGraph.tsx
│   │   ├── Timeline.tsx
│   │   └── ...
│   └── layout/                   # Layout components
│       ├── Sidebar.tsx
│       ├── TopBar.tsx
│       ├── Container.tsx
│       └── ...
├── lib/
│   ├── utils.ts                  # Utility functions
│   └── constants.ts              # Design constants
└── routes/
    ├── index.tsx                 # Landing page
    ├── login.tsx                 # Auth pages
    └── _authenticated/           # Protected routes
        ├── route.tsx             # Dashboard layout
        ├── analyze.tsx
        ├── results.$id.tsx
        └── ...
```

---

## Appendix C: Color Usage Guidelines

### When to Use Each Accent Color

**Teal (`--accent-teal`)**: 
- Primary CTAs
- Success states
- Links
- Active navigation items
- Focus indicators

**Violet (`--accent-violet`)**:
- Secondary actions
- Premium features
- Gradient complements
- Alternative highlights

**Success Green**:
- Low risk (0-39)
- Confirmation messages
- Positive trends
- Completed states

**Warning Amber**:
- Medium-high risk (40-89)
- Caution messages
- Important notices
- Pending states

**Danger Red**:
- Critical risk (90-100)
- Error messages
- Destructive actions
- Alert states

---

This comprehensive design specification provides the complete blueprint for transforming MKChain into an enterprise-grade blockchain forensics platform. Every component, interaction, and visual treatment has been carefully designed to match the quality and professionalism of industry leaders while maintaining the platform's unique identity and functional requirements.
