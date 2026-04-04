# Face Recognition Installation Plan

## After VS Build Tools Finishes:

1. Verify CMake and MSVC are available
2. Install dlib: `pip install dlib`
3. Install face_recognition: `pip install face_recognition`
4. Restart the Flask server
5. Test face recognition with a driver photo

---

## Troubleshooting if dlib still fails:

- Check Python version compatibility (3.11 is good)
- Ensure MSVC tools are in PATH
- May need to install Windows SDK separately
