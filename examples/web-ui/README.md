# GitHub Copilot Workshops - Frontend

Angular application for hosting GitHub Copilot workshop content. Supports multiple languages and dynamic workshop filtering.

## Prerequisites

- Node.js 20+
- npm

## Workshop Content Dependencies

This application requires workshop content from the adjacent `ip-workshops` directory:

```
../ip-workshops/
├── es/
│   ├── all-workshops.json
│   └── assets/
└── en/
    ├── all-workshops.json
    └── assets/
```

The `ip-workshops` directory contains:
- Workshop metadata (JSON files)
- Workshop markdown content
- Shared assets (images, data models)

The build process automatically copies filtered workshops and assets from `ip-workshops` to the Angular `public/` directory.

## Installation

```bash
npm install
```

## Development

Start the development server with all workshops:

```bash
# Spanish (default)
npm run start

# English
npm run start:en
```

Start with filtered workshops (based on `workshop-config.json`):

```bash
# Spanish
npm run start:filtered

# English
npm run start:filtered:en
```

The application runs at `http://localhost:4200/` and automatically reloads on file changes.

## Building

Build for production with all workshops:

```bash
# Spanish
npm run build

# English
npm run build:en
```

Build with filtered workshops:

```bash
# Spanish
npm run build:filtered

# English
npm run build:filtered:en
```

Build output is located in `dist/gh-copilot-playground/browser/`.

## Workshop Filtering

Control which workshops are included by editing `workshop-config.json`:

```json
["gh-copilot-fundamentals-react", "gh-copilot-intermediate-nodejs"]
```

An empty array `[]` includes all workshops.

## Internationalization

The application supports Spanish (default) and English:

- Source locale: Spanish (`es`)
- Available locales: English (`en`)
- Translation file: `src/locale/messages.en.xlf`

Extract new translation strings:

```bash
npm run extract-i18n
```

## Scripts Overview

- `prepare:all` / `prepare:all:en` - Copy all workshops and assets
- `prepare:filtered` / `prepare:filtered:en` - Copy filtered workshops based on config
- `build` / `build:en` - Full production build
- `build:filtered` / `build:filtered:en` - Production build with filtered workshops
- `start` / `start:en` - Development server with all workshops
- `start:filtered` / `start:filtered:en` - Development server with filtered workshops
- `swa:start` - Preview build with Azure Static Web Apps CLI

## Static Web App Configuration

The `staticwebapp.config.json` file configures Azure Static Web Apps routing:
- SPA fallback routing to `index.html`
- MIME type definitions
- Cache control headers

## Project Structure

```
gh-copilot-playground/
├── public/              # Static assets (generated from ip-workshops)
│   ├── workshops.json   # Filtered workshop metadata
│   └── ip-workshops/    # Workshop content and assets
├── scripts/             # Build and filtering scripts
│   ├── filterWorkshop.js
│   ├── copyAssets.js
│   └── copyFilteredAssets.js
├── src/                 # Angular application source
│   ├── app/
│   ├── locale/          # i18n translation files
│   └── styles.css
├── staticwebapp.config.json
└── workshop-config.json # Workshop filter configuration
```

## Testing

Run unit tests:

```bash
npm test
```




