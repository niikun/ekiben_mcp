import Part

# Part.makePlate does not exist (on purpose)
plate = Part.makePlate(250, 150, 12)
print("volume_mm3 =", plate.Volume)
