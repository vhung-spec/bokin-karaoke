"""BOKIN Karaoke Studio: karaoke videos for Vietnamese nhạc vàng and bolero, timed by ear.

Packages:
  core       project model, Vietnamese text, timing, clock maps, ASS compiler, layout, QC, edit operations
  importers  lyrics TXT, LRC, Suno word times, BOKIN approved releases, timing from another project
  media      ffprobe, peaks, sync checks between recordings
  render     MP4 rendering and verification, previews, output packages
  jobs       the disk-backed job queue and its worker
  aligners   optional automatic aligners (separate processes, proposals only)
  api        the local FastAPI service (127.0.0.1 only) and the editor page in web/
"""

__version__ = "0.6.0"
