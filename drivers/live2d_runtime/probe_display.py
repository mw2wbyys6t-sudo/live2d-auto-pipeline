"""Create a small hidden OpenGL surface for automated model verification."""
import os


def create_surface(pygame, size):
    flags = pygame.OPENGL | pygame.DOUBLEBUF
    if os.environ.get("LIVE2D_PROBE_VISIBLE") != "1":
        flags |= pygame.HIDDEN
    return pygame.display.set_mode(size, flags)
