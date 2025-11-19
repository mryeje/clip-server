#!/usr/bin/env python3
"""
Test different join group formats to find what works
"""
import json

def create_test_variations():
    """Create multiple test recipes with different join group formats"""
    
    base_recipe = {
        "media_url": "C:\\Users\\mryej\\Documents\\Python\\Marketing tools\\Clip Server\\clips\\U4ppmcUWAAM.mp4",
        "vertical": {"target": {"w": 1080, "h": 1920}},
        "clips": [
            {"id": "test1", "start": 130, "end": 135, "format": "center"},
            {"id": "test2", "start": 140, "end": 145, "format": "center"}
        ]
    }
    
    # Test 1: join_groups (snake_case)
    test1 = {
        "job_id": "join_test_snake_case",
        "recipe": {
            **base_recipe,
            "join_groups": [{"id": "combined", "clips": ["test1", "test2"]}]
        }
    }
    
    # Test 2: joinGroups (camelCase)  
    test2 = {
        "job_id": "join_test_camel_case",
        "recipe": {
            **base_recipe,
            "joinGroups": [{"id": "combined", "clips": ["test1", "test2"]}]
        }
    }
    
    # Test 3: joins (shorter name)
    test3 = {
        "job_id": "join_test_short",
        "recipe": {
            **base_recipe,
            "joins": [{"id": "combined", "clips": ["test1", "test2"]}]
        }
    }
    
    # Save all tests
    tests = [
        ("join_test_snake.json", test1),
        ("join_test_camel.json", test2), 
        ("join_test_short.json", test3)
    ]
    
    for filename, recipe in tests:
        with open(filename, "w") as f:
            json.dump(recipe, f, indent=2)
        print(f"✅ Created {filename}")
    
    print("\nTest each one to see which format the server accepts:")
    for filename, _ in tests:
        print(f"Invoke-RestMethod -Uri 'http://localhost:8000/process_recipe' -Method POST -ContentType 'application/json' -Body (Get-Content {filename} -Raw)")

if __name__ == "__main__":
    create_test_variations()