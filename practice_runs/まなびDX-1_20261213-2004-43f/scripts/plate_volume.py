import Part

# 250 x 150 x 12 mm plate
plate = Part.makeBox(250, 150, 12)
print("volume_mm3 =", plate.Volume)
