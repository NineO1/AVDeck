# AVDeck Hub - Comprehensive Project Plan

**Version:** 1.0  
**Status:** Planning Phase  
**Last Updated:** 2026-12-18

---

## Table of Contents
1. [Vision & Goals](#vision--goals)
2. [Project Structure](#project-structure)
3. [Technology Stack](#technology-stack)
4. [Hub Architecture](#hub-architecture)
5. [Configuration System](#configuration-system)
6. [Inter-App Communication](#inter-app-communication)
7. [Distribution & Portability](#distribution--portability)
8. [Implementation Phases](#implementation-phases)
9. [Performance Considerations](#performance-considerations)

---

## Vision & Goals

### Primary Objectives
- **Unified Hub:** Centralized management for 5 media processing apps (Captiona, Isola, Transcod, Siphon, MIDIA)
- **Workflow Integration:** Enable seamless data flow between apps (e.g., Isola stems → Transcod or MIDIA)
- **Performance First:** Prioritize feature richness and tool quality over speed, with smart file/folder organization
- **Portable Distribution:** Single .exe with no hardcoded paths, deployable anywhere
- **Customizable Design:** JSON-driven configuration for themes, UI layout, and hub-level settings

### Core Responsibilities of AVDeck Hub
1. **Installation/Uninstallation** of bundled apps
2. **File Transfer Bridge** between apps (workflow linking)
3. **Shared Theme & Performance Settings** (colors, fonts, layout, performance metrics)
4. **App Guidance & Documentation** (in-app help, tutorials)
5. **Configuration Management** (hub.json + app-specific configs)

### What Apps Keep Private
- Quality settings (video/audio bitrate, codec selections)
- Format selections (input/output file types)
- File naming and renaming logic
- Advanced codec-specific parameters
- App-internal UI layouts (unless specified in hub themes)

---

## Project Structure

### Directory Hierarchy

```
AVDeck/                                 # Root (portable, no hardcoded paths)
├── hub/                                # Hub application core
│   ├── src/
│   │   ├── main.py                    # Hub entry point
│   │   ├── ui/                        # UI components
│   │   │   ├── main_window.py
│   │   │   ├── theme_manager.py
│   │   │   ├── components/
│   │   │   │   ├── app_card.py
│   │   │   │   ├── settings_panel.py
│   │   │   │   └── file_transfer_widget.py
│   │   │   └── styles/
│   │   ├── core/
│   │   │   ├── app_manager.py         # Install/uninstall/launch apps
│   │   │   ├── config_manager.py      # Load/save JSON configs
│   │   │   ├── file_transfer.py       # Inter-app file management
│   │   │   └── app_registry.py        # Track installed apps
│   │   ├── config/
│   │   │   ├── hub.json              # Hub settings (theme, performance)
│   │   │   ├── theme.json            # Default theme template
│   │   │   └── schema/
│   │   │       ├── hub_schema.json   # Validation schema
│   │   │       └── app_schema.json
│   │   └── utils/
│   │       ├── path_resolver.py      # Relative path resolution
│   │       ├── logger.py             # Logging without hardcoded paths
│   │       └── validators.py
│   ├── requirements.txt               # Hub dependencies
│   └── tests/
│       ├── test_config_manager.py
│       ├── test_app_manager.py
│       └── test_file_transfer.py
│
├── apps/                              # Reserved for apps (created later)
│   ├── captiona/
│   ├── isola/
│   ├── transcod/
│   ├── siphon/
│   └── midia/
│
├── shared/                            # Shared resources
│   ├── data/                          # App data directory (created at runtime)
│   │   ├── projects/                 # Project files
│   │   ├── cache/                    # Temporary processing files
│   │   ├── exports/                  # Final outputs
│   │   └── logs/                     # Application logs
│   ├── templates/
│   │   ├── app_config_template.json  # Template for new apps
│   │   └── project_template.json
│   └── resources/
│       ├── icons/
│       ├── fonts/
│       └── media/
│
├── build/                             # Build artifacts
│   ├── dist/                         # Final .exe location
│   ├── spec/                         # PyInstaller specs
│   └── temp/
│
├── docs/                              # Documentation
│   ├── architecture.md
│   ├── developer_guide.md
│   ├── user_guide.md
│   └── app_integration.md
│
└── VERSION                           # Version file (read by hub at runtime)
```

### Key Design Principles

1. **Relative Paths Only:** All file operations use relative paths from executable location
2. **Runtime Directory Discovery:** Hub discovers its location at startup, no hardcoded C:\ or E:\ drives
3. **Shared Data Directory:** `shared/data/` acts as the bridge for inter-app communication
4. **Modular App Structure:** Each app is self-contained but respects hub configuration

---

## Technology Stack

### Hub Application
- **Language:** Python 3.10+ (portable, cross-platform ready)
- **GUI Framework:** PyQt6 or PySimpleGUI (lightweight, customizable)
- **Config Management:** JSON (native Python support, human-editable)
- **Build/Distribution:** PyInstaller (Python → .exe, fully portable)
- **Logging:** Python logging module (console + file, no hardcoded paths)

### Apps (Recommendations - To Be Decided Per App)
- **Captiona:** Python + librosa (audio), model loaders for translation
- **Isola:** Python + librosa/pydub + audio processing libraries
- **Transcod:** Python + ffmpeg-python wrapper
- **Siphon:** Python + requests/urllib + web download libraries
- **MIDIA:** Python + music_21 or similar MIDI libraries

### Shared Tools
- **FFmpeg:** External binary (bundled with .exe distribution)
- **Model Files:** Downloaded on first run, cached in `shared/data/models/`

---

## Hub Architecture

### Core Modules

#### 1. **App Manager** (`app_manager.py`)
Responsibilities:
- Discover installed apps in `apps/` directory
- Install new apps (copy files, initialize config)
- Uninstall apps (remove files, cleanup)
- Launch apps (subprocess management, environment setup)
- Track app status (running, idle, error)

#### 2. **Configuration Manager** (`config_manager.py`)
Responsibilities:
- Load/save `hub.json` (theme, performance settings)
- Load/save app-specific configs
- Validate JSON against schemas
- Merge defaults with user overrides
- Handle config versioning/migrations

#### 3. **File Transfer Manager** (`file_transfer.py`)
Responsibilities:
- Create transfer bridges between apps
- Manage `shared/data/projects/` workspace
- Track project metadata (source app, files, type)
- Handle drag-and-drop between app windows
- Cleanup temporary files

#### 4. **App Registry** (`app_registry.py`)
Responsibilities:
- Maintain list of available apps
- Track app versions
- Manage app capabilities/features
- Store inter-app linking rules (which apps can receive from which)

#### 5. **Path Resolver** (`utils/path_resolver.py`)
Responsibilities:
- Determine executable location at runtime
- Build all relative paths from base location
- Provide absolute paths to other modules
- Handle Windows/cross-platform compatibility

#### 6. **Theme Manager** (`ui/theme_manager.py`)
Responsibilities:
- Load theme.json
- Apply colors, fonts, layout to UI
- Provide theme override for apps (if they support it)
- Handle dark mode, custom palettes

---

## Configuration System

### Hub Configuration (`hub.json`)

```json
{
  "version": "1.0.0",
  "hub": {
    "name": "AVDeck",
    "theme": "dark",
    "language": "en",
    "performanceMode": "balanced"
  },
  "ui": {
    "windowWidth": 1200,
    "windowHeight": 800,
    "appCardSize": "medium",
    "showConsole": false
  },
  "paths": {
    "projectsDir": "shared/data/projects",
    "cacheDir": "shared/data/cache",
    "exportsDir": "shared/data/exports",
    "logsDir": "shared/data/logs"
  },
  "performance": {
    "maxConcurrentApps": 2,
    "cacheCleanupIntervalHours": 24,
    "logRetentionDays": 30
  },
  "apps": {
    "autoUpdate": false,
    "installDir": "apps"
  }
}
```

### Theme Configuration (`theme.json`)

```json
{
  "version": "1.0.0",
  "name": "dark_default",
  "colors": {
    "primary": "#1E1E1E",
    "secondary": "#2D2D2D",
    "accent": "#0078D4",
    "text": "#FFFFFF",
    "textSecondary": "#B0B0B0"
  },
  "typography": {
    "fontFamily": "Segoe UI",
    "fontSize": {
      "default": 10,
      "header": 14,
      "title": 18
    }
  },
  "layout": {
    "appCardLayout": "grid",
    "appCardColumns": 3,
    "sidebarWidth": 250
  }
}
```

### App Configuration Template (`app_config_template.json`)

```json
{
  "appId": "captiona",
  "version": "1.0.0",
  "name": "Captiona",
  "description": "SRT Creator & Translator",
  "installed": true,
  "settings": {
    "general": {
      "defaultLanguage": "en",
      "autoSave": true,
      "saveInterval": 300
    },
    "appearance": {
      "theme": "inherit_from_hub",
      "customization": {}
    },
    "performance": {
      "threadPool": 4,
      "batchProcessing": true
    }
  },
  "paths": {
    "appRoot": "apps/captiona",
    "configFile": "apps/captiona/config.json",
    "dataDir": "shared/data/projects/captiona"
  },
  "capabilities": {
    "acceptsFrom": ["raw_audio", "video"],
    "outputTypes": ["srt", "translated_srt"]
  }
}
```

---

## Inter-App Communication

### File Transfer Flow

1. **User initiates transfer** in Hub UI
   - Selects source app and output files
   - Selects destination app(s)

2. **Hub creates transfer package**
   - Creates folder: `shared/data/projects/{projectId}/`
   - Copies files to transfer folder
   - Generates metadata: `transfer_manifest.json`

3. **Manifest Contents**
   ```json
   {
     "projectId": "proj_12345",
     "sourceApp": "isola",
     "sourceTimestamp": "2026-12-18T02:50:00Z",
     "files": [
       {
         "type": "stem",
         "name": "vocals.wav",
         "path": "shared/data/projects/proj_12345/vocals.wav",
         "metadata": {"duration": 180.5, "sampleRate": 44100}
       }
     ],
     "recipientApps": ["transcod", "midia"],
     "readyForProcessing": true
   }
   ```

4. **Destination app loads**
   - Checks for available transfers in `shared/data/projects/`
   - Displays transfer UI to user
   - Processes files
   - Outputs results to `shared/data/exports/`

### Workflow Example: Isola → Transcod

```
User in Isola:
  1. Separates audio into stems (vocals, drums, bass, etc.)
  2. Clicks "Send to Transcod"
  
Hub:
  1. Creates transfer package
  2. Copies stems to shared folder
  3. Launches Transcod with transfer ID
  
Transcod:
  1. Auto-detects transfer
  2. Shows available stems for conversion
  3. User selects format, quality
  4. Outputs converted files
  5. Offers to send results back to Hub or another app
```

### Reverse Transfer (Results Back to Hub)
- Apps output final results to `shared/data/exports/`
- Hub monitors export folder
- User can download, archive, or chain to another app

---

## Distribution & Portability

### Key Principles

1. **No Hardcoded Paths**
   - ❌ Bad: `C:\Users\username\AVDeck\apps\captiona`
   - ✅ Good: `./apps/captiona` (relative to executable)

2. **Runtime Path Discovery**
   ```python
   import os
   BASE_PATH = os.path.dirname(os.path.abspath(__file__))
   HUB_PATH = os.path.join(BASE_PATH, 'hub')
   APPS_PATH = os.path.join(BASE_PATH, 'apps')
   ```

3. **Environment Variables (Optional)**
   - Hub can set `AVDECK_HOME` for sub-processes
   - Apps read from environment, fall back to relative paths

4. **Portable .exe Build**
   - PyInstaller bundles Python runtime + hub + all dependencies
   - Single executable or folder distribution
   - User extracts to any location
   - Hub works immediately (no installation required)

### PyInstaller Strategy

```
pyinstaller --onedir --windowed \
  --add-data "hub/config:config" \
  --add-data "shared:shared" \
  --specpath build/spec \
  --distpath build/dist \
  hub/src/main.py
```

Result: `AVDeck.exe` in `build/dist/` with all dependencies bundled.

---

## Implementation Phases

### Phase 1: Hub Foundation (Weeks 1-3)
**Goal:** Core hub infrastructure running

**Deliverables:**
- [ ] Project structure created
- [ ] Path resolver working (portable)
- [ ] Configuration system (load/save JSON)
- [ ] Basic GUI window
- [ ] App manager skeleton
- [ ] Unit tests for path resolution & config

**Technology:**
- Python 3.10 + PyQt6
- JSON config files
- PyInstaller setup

**Success Criteria:**
- Hub launches without hardcoded paths
- Config loads and saves correctly
- Project structure is clean and organized

---

### Phase 2: Hub UI & App Management (Weeks 4-6)
**Goal:** Functional hub UI with app installation

**Deliverables:**
- [ ] Main dashboard UI
- [ ] App card components (showing installed apps)
- [ ] App installation workflow
- [ ] App launch functionality
- [ ] Settings panel (theme, performance)
- [ ] Integration tests

**Success Criteria:**
- User can see installed apps
- User can launch apps from hub
- Theme changes apply visually
- Performance settings persist

---

### Phase 3: File Transfer System (Weeks 7-9)
**Goal:** Inter-app communication working

**Deliverables:**
- [ ] File transfer manager
- [ ] Transfer manifest system
- [ ] Drag-and-drop UI
- [ ] Project folder structure
- [ ] Transfer history/logging
- [ ] Integration tests with mock apps

**Success Criteria:**
- Files can be transferred between apps
- Manifests are created and read correctly
- Transfer history is tracked

---

### Phase 4: Polish & Distribution (Weeks 10-12)
**Goal:** Production-ready .exe

**Deliverables:**
- [ ] Error handling and recovery
- [ ] Logging system
- [ ] User documentation
- [ ] PyInstaller build script
- [ ] Cross-platform testing (Windows primarily)
- [ ] Performance optimization

**Success Criteria:**
- .exe works on fresh Windows installations
- No errors from missing paths or dependencies
- Hub is intuitive and responsive

---

### Phase 5: First App Integration (Weeks 13+)
**Goal:** Captiona ready to work with hub

**Deliverables:**
- [ ] Captiona repository created
- [ ] Config integration with hub
- [ ] File transfer support
- [ ] Hub theme override (optional)
- [ ] Launch/close from hub

**Success Criteria:**
- Captiona opens from hub
- Receives transfer manifests
- Sends outputs to exports folder

---

## Performance Considerations

### Design Decisions

1. **Lazy Loading**
   - App configs loaded only when needed
   - Theme applied asynchronously
   - File transfers processed in background

2. **Caching**
   - Config files cached in memory (60-second TTL)
   - Avoid repeated JSON parsing
   - Clear cache on explicit config save

3. **Async Operations**
   - App launching in separate thread
   - File transfers non-blocking
   - UI remains responsive

4. **Resource Management**
   - Limit concurrent app instances (configurable)
   - Regular cache cleanup
   - Log file rotation

5. **File Organization**
   - Separate `cache/` for temporary files
   - Regular cleanup tasks
   - Organized by project ID for easy navigation

### Monitoring
- Hub logs performance metrics
- Track app startup times
- Monitor memory usage
- Alert on resource limits

---

## Next Steps

1. **Review this plan** and confirm alignment
2. **Identify any changes** or clarifications needed
3. **Approve Phase 1** to begin development
4. **Rephrase Phase 1 tasks** before coding each module

---

## Appendix: Technology Rationale

| Decision | Why |
|----------|-----|
| Python | Portable, cross-platform, rich ecosystem for media processing |
| PyQt6 | Mature, customizable, native look-and-feel on Windows |
| JSON | Human-readable, native Python support, easy to extend |
| PyInstaller | Proven .exe bundling, handles dependencies automatically |
| Relative Paths | Enables any installation location, no registry/env vars required |
| Modular Structure | Each component is testable, replaceable, scalable |

---

**End of Project Plan**

Questions? Clarifications needed before we proceed to Phase 1?
