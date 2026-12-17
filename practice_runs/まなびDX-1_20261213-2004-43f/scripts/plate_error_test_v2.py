import Part

# fixed: makePlate -> makeBox (length, width, height in mm)
plate = Part.makeBox(250, 150, 12)
print("volume_mm3 =", plate.Volume)
