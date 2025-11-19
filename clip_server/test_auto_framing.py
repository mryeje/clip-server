#!/usr/bin/env python3
"""Test auto-framing installation"""

def test_imports():
    """Test that all required modules can be imported"""
    print("Testing imports...")
    
    try:
        import numpy as np
        print(f"✅ numpy {np.__version__} imported successfully")
    except ImportError as e:
        print(f"❌ numpy import failed: {e}")
        return False
    
    try:
        import cv2
        print(f"✅ opencv {cv2.__version__} imported successfully")
    except ImportError as e:
        print(f"❌ opencv import failed: {e}")
        return False
    
    try:
        import ultralytics
        print("✅ ultralytics imported successfully")
    except ImportError as e:
        print(f"❌ ultralytics import failed: {e}")
        return False
    
    try:
        import mediapipe as mp
        print(f"✅ mediapipe {mp.__version__} imported successfully")
    except ImportError as e:
        print(f"⚠️ mediapipe import failed (optional): {e}")
    
    return True

def test_yolo_model():
    """Test YOLOv8 model loading"""
    print("\nTesting YOLOv8 model...")
    try:
        from ultralytics import YOLO
        # This will download the model if not present
        model = YOLO('yolov8n.pt')
        print("✅ YOLOv8 model loaded successfully")
        
        # Test a dummy prediction to ensure it works
        import numpy as np
        dummy_frame = np.zeros((480, 640, 3), dtype=np.uint8)
        results = model(dummy_frame, verbose=False)
        print("✅ YOLOv8 inference test passed")
        return True
        
    except Exception as e:
        print(f"❌ YOLOv8 test failed: {e}")
        return False

def test_auto_framing_module():
    """Test our auto_framing module"""
    print("\nTesting auto_framing module...")
    try:
        import sys
        import os
        
        # Add current directory to path if needed
        current_dir = os.path.dirname(os.path.abspath(__file__))
        if current_dir not in sys.path:
            sys.path.insert(0, current_dir)
        
        from auto_framing import AutoFramingAnalyzer, get_auto_framing_for_recipe
        print("✅ auto_framing module imported successfully")
        
        # Test analyzer creation
        analyzer = AutoFramingAnalyzer()
        print("✅ AutoFramingAnalyzer created successfully")
        return True
        
    except ImportError as e:
        print(f"❌ auto_framing module import failed: {e}")
        print("Make sure you created the auto_framing.py file in the clip_server directory")
        return False
    except Exception as e:
        print(f"❌ auto_framing test failed: {e}")
        return False

if __name__ == "__main__":
    print("🎯 Testing auto-framing installation...\n")
    
    imports_ok = test_imports()
    
    if imports_ok:
        model_ok = test_yolo_model()
        module_ok = test_auto_framing_module()
        
        if model_ok and module_ok:
            print("\n🎉 Auto-framing installation test PASSED!")
            print("\nYou can now use 'format': 'auto' in your recipes!")
            print("\nExample recipe:")
            print('{"vertical": {"format": "auto"}}')
        else:
            print("\n⚠️ Some tests failed - check the errors above")
    else:
        print("\n❌ Installation test FAILED - missing critical dependencies")