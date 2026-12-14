# coding=utf-8

import re

# The command at the start of a line, such as G1, and a line number before it
COMMAND = re.compile(r"\s*(?:N\d+\s*)?[GMT]\d+(?:\.\d+)?")

# A parameter of a command, such as X12.5 or E-.8
PARAMETER = re.compile(r"([A-Z])\s*([-+]?(?:\d+\.?\d*|\.\d+))")

# Heights closer together than this are the same layer
Z_TOLERANCE = 0.001


def parameters(cmd):
    cmd = cmd.upper()
    command = COMMAND.match(cmd)
    if command:
        cmd = cmd[command.end() :]
    return {letter: float(value) for letter, value in PARAMETER.findall(cmd)}


class LayerCounter(object):
    """
    Counts the layers a print has started, from the G-code sent to the printer.

    OctoPrint strips comments before it sends G-code, so a slicer's layer markers such as Cura's
    ;LAYER:0 never get here. Instead, a layer starts when the printer extrudes while moving at a
    height above the last layer. Extruding below the last layer starts the count again, so a purge
    line printed higher up before the first layer, such as Cura's at Z0.28 above a 0.2 mm first
    layer, is not counted as a layer.

    The positioning modes (G90, G91, M82 and M83) are followed all the time, as a print's start
    G-code may set them before start() is called. Moves are only read between start() and stop(),
    so the printer's G-code is not parsed once the layers needed are counted.
    """

    def __init__(self):
        self.counting = False
        self.relative = False
        self.relative_e = False
        self.layers = 0
        self.layer_z = None
        self.z = None
        self.e = 0.0

    def start(self):
        """
        Count the layers from here on, from zero
        :return:
        """
        self.layers = 0
        self.layer_z = None
        # Unknown until the next move with a Z
        self.z = None
        # Taking the extruder to be at zero counts the first moves that extrude as extruding, at worst
        self.e = 0.0
        self.counting = True

    def stop(self):
        self.counting = False

    def sent(self, gcode, cmd):
        """
        Follow one command sent to the printer
        :param gcode: the command's code, such as G1
        :param cmd: the whole command, without comments
        :return:
        """
        if gcode == "G90":
            self.relative = self.relative_e = False
        elif gcode == "G91":
            self.relative = self.relative_e = True
        elif gcode == "M82":
            self.relative_e = False
        elif gcode == "M83":
            self.relative_e = True
        elif not self.counting:
            return
        elif gcode in ("G0", "G1", "G2", "G3"):
            self.move(parameters(cmd))
        elif gcode == "G92":
            self.set_position(parameters(cmd))
        elif gcode == "G28":
            homed = parameters(cmd)
            if "Z" in homed or not any(axis in homed for axis in "XYZ"):
                self.z = None

    def move(self, params):
        if "Z" in params:
            if not self.relative:
                self.z = params["Z"]
            elif self.z is not None:
                self.z += params["Z"]

        extruding = False
        if "E" in params:
            if self.relative_e:
                extruding = params["E"] > 0
                self.e += params["E"]
            else:
                extruding = params["E"] > self.e
                self.e = params["E"]

        # Only a move across the bed prints, extruding on the spot primes the nozzle after a retraction
        if (
            not extruding
            or self.z is None
            or not any(axis in params for axis in "XYIJR")
        ):
            return

        if self.layer_z is None or self.z < self.layer_z - Z_TOLERANCE:
            # The first layer, or one below the last: what was printed before it was a purge line
            self.layers = 1
            self.layer_z = self.z
        elif self.z > self.layer_z + Z_TOLERANCE:
            self.layers += 1
            self.layer_z = self.z

    def set_position(self, params):
        if not params:
            # G92 on its own sets every axis to zero
            params = {"Z": 0.0, "E": 0.0}
        if "Z" in params:
            self.z = params["Z"]
        if "E" in params:
            self.e = params["E"]
