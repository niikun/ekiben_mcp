try:
    import ezdxf
    print("ezdxf =", ezdxf.__version__)
except Exception as e:
    print("ezdxf not available:", e)
