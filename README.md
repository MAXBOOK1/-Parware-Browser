> **1.15.7 status:** A minimal PySide6/WebView2 browser shell and Windows native
> bridge source are present but have not been compiled or runtime-tested on Windows.
> See [build and test instructions](docs/1.15.7-development-status.md). The legacy
> 0.12.0 description below does not describe the current implementation.

# 🛡️ Parware Browser
### Privacy. Freedom. Control.

**A Windows desktop web browser focused on simplicity, performance, and browsing control.**

Welcome to **Parware Browser**, a desktop web browser designed to provide a straightforward browsing experience with built-in advertising protection, configurable filtering options, and a clean interface.

Parware Browser is built with Python, PySide6, and Qt WebEngine. It combines the flexibility of modern web technologies with a desktop application experience designed for Windows users.

Version **0.12.0** marks the first public release of Parware Browser. This release represents the beginning of the project and establishes its initial foundation for future development, improvements, and new features.

Our vision is simple:

**Make browsing more comfortable, more controlled, and less cluttered.**

---

# 📌 Table of Contents

- [Introduction](#-introduction)
- [What Is Parware Browser?](#-what-is-parware-browser)
- [Our Vision](#-our-vision)
- [Core Features](#-core-features)
- [Built-in Ad Blocking](#-built-in-ad-blocking)
- [Filtering Modes](#-filtering-modes)
- [Performance and Optimization](#-performance-and-optimization)
- [User Experience](#-user-experience)
- [Technology Stack](#-technology-stack)
- [System Requirements](#-system-requirements)
- [Installation Guide](#-installation-guide)
- [Release Information](#-release-information)
- [Advantages](#-advantages)
- [Known Limitations](#-known-limitations)
- [Privacy and Security](#-privacy-and-security)
- [Future Development](#-future-development)
- [Feedback and Bug Reports](#-feedback-and-bug-reports)
- [Project Status](#-project-status)
- [Final Words](#-final-words)

---

# 🌐 Introduction

The modern web is full of content, services, advertisements, scripts, and background requests.

While these technologies make websites more interactive, they can also create a less comfortable browsing experience.

Parware Browser was created with the idea of providing a simpler desktop browsing environment while offering additional control over certain unwanted web requests.

Rather than attempting to become an overly complicated application, Parware focuses on a few important principles:

- Simplicity.
- Performance.
- Built-in filtering.
- Practical functionality.
- A clean browsing experience.
- Continuous improvement.

Parware Browser is an independent software project. Its first public release is an early step toward building a more complete desktop browser.

# 🛡️ What Is Parware Browser?

Parware Browser is a Windows desktop web browser developed using Python and the Qt framework.

Its browsing engine is powered by Qt WebEngine, which is based on Chromium technology.

The application integrates several components into one desktop experience:

- A graphical browser interface.
- Web content rendering.
- Built-in advertising-domain filtering.
- Configurable filtering modes.
- Application version information.
- A Windows installation package.

The main objective is to provide users with a browser that is easy to install, straightforward to use, and equipped with useful built-in filtering functionality.

Parware Browser is not intended to replace every browser or provide every advanced feature available in established commercial browsers.

Instead, it is an independently developed project that will continue evolving through future releases.

# 🎯 Our Vision

We believe that a browser should make accessing the web straightforward.

A browser should not need an unnecessarily complicated interface to provide useful functionality.

Parware Browser follows three main principles:

### 1. Privacy

Give users more control over certain advertising-related requests and unwanted web content.

### 2. Freedom

Provide a straightforward browsing experience without requiring users to configure numerous complicated settings before getting started.

### 3. Control

Offer configurable filtering behavior so users can choose between a performance-focused mode and a more extensive filtering mode.

These principles are represented in our official slogan:

**Privacy. Freedom. Control.**

---

# ✨ Core Features

## 1. Built-in Advertising Protection

Parware Browser includes an integrated filtering system designed to block supported advertising-related domains and requests.

The system uses built-in blocking rules to prevent selected requests from reaching supported advertising domains.

The browser also includes additional filtering for certain YouTube advertising-related domains and paths.

The purpose of this feature is to reduce some unwanted advertising activity while browsing.

Please note that advertising systems change frequently, and no filtering system can guarantee that every advertisement will be blocked.

## 2. Fast Filtering Mode

Fast is the default filtering mode in Parware Browser.

It is designed to prioritize a more performance-focused browsing experience.

Fast mode:

- Uses integrated domain-blocking rules.
- Retains the built-in blocking functionality.
- Avoids intensive EasyList and EasyPrivacy checks on every request.
- Reduces some filtering-related processing overhead.
- Provides a lighter filtering configuration.

Fast mode is intended for users who prefer a balance between browsing performance and built-in advertising protection.

## 3. Full Filtering Mode

Parware Browser also provides a Full filtering mode.

Unlike Fast mode, Full mode performs additional filtering checks using EasyList and EasyPrivacy rules.

This mode is intended for users who prefer more extensive filtering, even if it introduces additional processing overhead.

The availability and effectiveness of individual rules may depend on the website and the filtering lists being used.

## 4. Windows Desktop Experience

Parware Browser is packaged as a Windows desktop application.

The distribution package includes the required application runtime components.

Users do not need to install Python separately to run the packaged application.

## 5. Application Information

The browser includes an About section that provides information about the application and its underlying technologies.

This includes:

- Browser version.
- Qt version.
- Chromium version.

These details help users identify the software version they are running.

---

# 🛑 Built-in Ad Blocking

Advertising protection is one of the important components of Parware Browser.

The integrated filtering system is designed to reduce selected advertising-related requests.

### How does it work?

When a website attempts to load a resource, the browser's filtering system can evaluate supported requests against its blocking rules.

If a request matches a blocking rule, the browser can prevent that request from proceeding.

This can help reduce some unwanted advertising-related network activity.

### Filtering capabilities

The current release includes:

- Integrated domain-blocking rules.
- Additional YouTube advertising-related domain filtering.
- Filtering behavior controlled by the selected mode.
- A performance-focused default configuration.

### Important information

Parware Browser does not guarantee complete advertisement removal.

Some advertisements may still appear because of:

- Changes to advertising networks.
- New or unknown advertising domains.
- First-party advertising systems.
- Website-specific advertising implementations.
- Filtering rules that do not cover a particular request.

Advertising protection will remain an area of potential improvement in future releases.

---

# ⚙️ Filtering Modes

Parware Browser currently provides two filtering modes.

| Feature | Fast | Full |
|---|---|---|
| Default mode | Yes | No |
| Built-in domain blocking | Yes | Yes |
| Additional filtering checks | Reduced | More extensive |
| EasyList checks | Skipped in the main request filtering path | Enabled |
| EasyPrivacy checks | Skipped in the main request filtering path | Enabled |
| Performance priority | Higher | More filtering-focused |

### Fast Mode

Fast mode is the default configuration.

It is designed to minimize the overhead associated with more extensive filtering checks while retaining the integrated domain-blocking rules.

### Full Mode

Full mode enables additional EasyList and EasyPrivacy filtering checks.

It is intended for users who want more extensive filtering behavior.

The best mode depends on the user's preferences, browsing habits, and system performance.

---

# 🚀 Performance and Optimization

Performance is an important consideration in Parware Browser.

A desktop browser should provide a comfortable experience when opening websites, navigating between pages, and loading web content.

The Fast filtering mode was introduced to reduce the processing overhead associated with extensive filtering checks.

The application is built on Qt WebEngine, allowing it to use Chromium-based web rendering technology.

### Performance goals

Future optimization work may focus on:

- Reducing unnecessary processing.
- Improving startup behavior.
- Improving browsing responsiveness.
- Optimizing resource usage.
- Improving stability.
- Refining filtering performance.

Actual performance depends on the computer's hardware, operating system, website complexity, and network conditions.

No specific performance improvement is guaranteed across all systems.

---

# 🎨 User Experience

Parware Browser aims to provide a straightforward desktop experience.

The project prioritizes practical functionality over unnecessary interface complexity.

The application is designed around:

- A desktop graphical interface.
- Web content displayed through Qt WebEngine.
- Built-in filtering functionality.
- Accessible application information.
- A Windows installation experience.

Future releases may introduce additional customization and interface improvements.

---

# 🧰 Technology Stack

Parware Browser uses the following technologies:

| Technology | Purpose |
|---|---|
| Python 3.13 | Main application programming language |
| PySide6 | Desktop graphical interface |
| Qt Widgets | Interface components |
| Qt WebEngine | Web content rendering |
| Chromium | Underlying browser technology |
| Inno Setup | Windows installer creation |
| PyInstaller | Application packaging |

### Why Python and PySide6?

Python provides a flexible development environment, while PySide6 provides access to Qt's desktop application framework.

Qt WebEngine provides the web-rendering component required for displaying modern websites.

Together, these technologies form the foundation of Parware Browser.

---

# 💻 System Requirements

Parware Browser 0.12.0 is designed for Windows desktop computers.

### Supported platform

- Windows desktop operating systems.
- 64-bit Windows environments.

### Recommended environment

- A reasonably modern Windows computer.
- An up-to-date operating system.
- An active internet connection for browsing websites.

Performance will vary depending on available hardware and the websites being accessed.

---

# 📥 Installation Guide

Installing Parware Browser is intended to be straightforward.

### Method 1: Windows Installer

1. Open the official Parware Browser GitHub repository.
2. Navigate to the Releases section.
3. Open the latest available release.
4. Download the file named `ParwareBrowser-Setup-0.12.0.exe`.
5. Run the installer.
6. Follow the installation wizard.
7. Complete the installation.
8. Launch Parware Browser from the Start Menu or desktop shortcut if created.

### Method 2: Release Package

Users who want the complete release package can download the ZIP archive from the Releases section.

Extract the archive and follow the included instructions.

**Recommendation:** Most users should choose the Windows Installer because it provides a more convenient installation process.

---

# 📦 Release Information

## Parware Browser 0.12.0

<details>
<summary>View release details</summary>

| Property | Information |
|---|---|
| Product | Parware Browser |
| Version | 0.12.0 |
| Release type | First Public Release |
| Platform | Windows |
| Main language | Python |
| Interface framework | PySide6 |
| Web engine | Qt WebEngine |
| Default filtering | Fast |
| Alternative filtering | Full |
| Installer technology | Inno Setup |

</details>

This release establishes the initial public version of the project.

It is the first step in the development of Parware Browser and provides the foundation for future improvements.

---

# ✅ Advantages

The current version offers several advantages:

1. **Built-in filtering:** Advertising-related filtering is integrated into the browser.
2. **Fast by default:** Fast mode is enabled by default.
3. **Alternative filtering:** Users can select Full mode.
4. **Simple installation:** A Windows installer is available.
5. **Chromium-based rendering:** Uses Qt WebEngine.
6. **Desktop application:** Runs as a Windows desktop program.
7. **Independent development:** The project can evolve according to its development goals.
8. **Clear version information:** Users can identify the browser and underlying technology versions.

---

# ⚠️ Known Limitations

Parware Browser 0.12.0 is its first public release.

It is important to understand that the project is still in an early stage.

### Current limitations include:

- Advertising blocking is not guaranteed to work on every website.
- Some advertisements may remain visible.
- Fast mode does not perform the same extensive filtering checks as Full mode.
- Full mode may introduce additional processing overhead.
- Website compatibility may vary.
- Mobile versions are not currently included.
- macOS and Linux versions are not included.
- Account synchronization is not currently included.
- Cross-device synchronization is not currently included.
- Some advanced browser features may not be available.
- Future compatibility improvements may be necessary as websites change.

These limitations may change as the project develops.

---

# 🔐 Privacy and Security

Privacy and security are important considerations in browser development.

Parware Browser includes filtering functionality intended to block selected advertising-related requests.

However, advertising protection should not be confused with complete privacy protection.

The presence of an ad blocker does not automatically guarantee:

- Complete anonymity.
- Protection against every tracking method.
- Protection against malicious websites.
- Complete prevention of data collection.
- Complete protection against phishing.
- Complete online security.

Users should continue following good security practices when browsing the internet.

These include keeping their operating system updated, avoiding suspicious downloads, and being careful when entering personal information on websites.

---

# 🛠️ Future Development

Parware Browser 0.12.0 is the beginning of the project, not the end.

Future development may focus on improving existing functionality and introducing additional features.

Potential development areas include:

### Performance
- Further filtering optimization.
- Better resource management.
- Improved application responsiveness.
- Startup performance improvements.

### Privacy and Filtering
- Improved filtering rules.
- Better filtering compatibility.
- Additional advertising-related blocking improvements.
- More configurable filtering options.

### User Interface
- Additional interface customization.
- Improved application settings.
- Better visual consistency.
- Additional usability improvements.

### Stability
- Bug fixes.
- Improved error handling.
- Better compatibility with different websites.
- More extensive testing.

### Platform Support
- Evaluation of additional desktop platforms in the future.

**Note:** These are potential development goals, not promises that every feature will be included.

---

# 🐛 Feedback and Bug Reports

Feedback is important for an early-stage project.

If you encounter an issue while using Parware Browser, you can help by reporting it through the GitHub Issues section.

When submitting a bug report, please include:

1. The browser version.
2. Your Windows version.
3. A description of the problem.
4. Steps to reproduce the issue.
5. Any relevant error messages.
6. Screenshots when useful.

Clear reports make it easier to investigate and reproduce problems.

You can also submit suggestions for improvements and new functionality.

---

# 📊 Project Status

**Current version: 0.12.0**

**Release stage: First Public Release**

Parware Browser has reached its first public release.

The current version provides the initial browsing experience, integrated filtering functionality, and Windows installation package.

The project remains under development, and future releases may include improvements, fixes, and additional functionality.

---

# ❤️ Final Words

Thank you for taking the time to explore Parware Browser.

Every project starts somewhere, and version 0.12.0 represents the first public step for this project.

Parware Browser is built around a simple idea: provide a straightforward browsing experience with useful built-in functionality and room for continuous improvement.

We appreciate everyone who tries the browser, reports issues, shares feedback, and supports the project.

Your feedback can help shape the future of Parware Browser.

**This is only the beginning.**

---

<p align="center">

# 🛡️ Parware Browser

### Privacy. Freedom. Control.

**Version 0.12.0 — First Public Release**

</p>
