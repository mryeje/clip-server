#!/usr/bin/env python3
"""
Markdown Decoder - Fixes garbled Unicode/URL encoded icons and symbols
"""
import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext
import urllib.parse
import re
import os


class MarkdownDecoderApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Markdown Unicode/URL Decoder")
        self.root.geometry("900x700")
        
        self.current_file = None
        self.original_content = ""
        
        # Create menu bar
        menubar = tk.Menu(root)
        root.config(menu=menubar)
        
        file_menu = tk.Menu(menubar, tearoff=0)
        menubar.add_cascade(label="File", menu=file_menu)
        file_menu.add_command(label="Open Markdown File", command=self.open_file)
        file_menu.add_command(label="Save", command=self.save_file)
        file_menu.add_command(label="Save As...", command=self.save_as_file)
        file_menu.add_separator()
        file_menu.add_command(label="Exit", command=root.quit)
        
        # Create toolbar
        toolbar = tk.Frame(root, bd=1, relief=tk.RAISED)
        toolbar.pack(side=tk.TOP, fill=tk.X, padx=5, pady=5)
        
        tk.Button(toolbar, text="Open File", command=self.open_file).pack(side=tk.LEFT, padx=2)
        tk.Button(toolbar, text="Decode", command=self.decode_content).pack(side=tk.LEFT, padx=2)
        tk.Button(toolbar, text="Save", command=self.save_file).pack(side=tk.LEFT, padx=2)
        tk.Button(toolbar, text="Revert", command=self.revert_content).pack(side=tk.LEFT, padx=2)
        
        # File info label
        self.file_label = tk.Label(root, text="No file loaded", anchor=tk.W)
        self.file_label.pack(fill=tk.X, padx=5, pady=2)
        
        # Create text area with scrollbar
        text_frame = tk.Frame(root)
        text_frame.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        
        self.text_area = scrolledtext.ScrolledText(
            text_frame, 
            wrap=tk.WORD, 
            font=("Courier New", 10),
            undo=True
        )
        self.text_area.pack(fill=tk.BOTH, expand=True)
        
        # Status bar
        self.status_bar = tk.Label(root, text="Ready", bd=1, relief=tk.SUNKEN, anchor=tk.W)
        self.status_bar.pack(side=tk.BOTTOM, fill=tk.X)
        
    def open_file(self):
        """Open and display a markdown file"""
        filename = filedialog.askopenfilename(
            title="Select Markdown File",
            filetypes=[
                ("Markdown files", "*.md"),
                ("Text files", "*.txt"),
                ("All files", "*.*")
            ]
        )
        
        if filename:
            try:
                with open(filename, 'r', encoding='utf-8') as f:
                    content = f.read()
                
                self.current_file = filename
                self.original_content = content
                self.text_area.delete(1.0, tk.END)
                self.text_area.insert(1.0, content)
                
                self.file_label.config(text=f"File: {os.path.basename(filename)}")
                self.status_bar.config(text=f"Loaded: {filename}")
                
            except Exception as e:
                messagebox.showerror("Error", f"Failed to open file:\n{str(e)}")
    
    def decode_content(self):
        """Decode URL and Unicode encodings in the text"""
        content = self.text_area.get(1.0, tk.END)
        
        if not content.strip():
            messagebox.showwarning("Warning", "No content to decode!")
            return
        
        decoded = content
        changes_made = False
        
        # Decode URL encoding (e.g., %20, %E2%9C%85)
        try:
            # Find all URL encoded sequences
            if '%' in decoded:
                temp_decoded = urllib.parse.unquote(decoded)
                if temp_decoded != decoded:
                    decoded = temp_decoded
                    changes_made = True
        except Exception as e:
            print(f"URL decode error: {e}")
        
        # Decode Unicode escape sequences (e.g., \u2705, \U0001F4DD)
        try:
            # Handle \uXXXX format
            if '\\u' in decoded:
                temp_decoded = decoded.encode().decode('unicode-escape')
                if temp_decoded != decoded:
                    decoded = temp_decoded
                    changes_made = True
        except Exception as e:
            print(f"Unicode decode error: {e}")
        
        # Decode HTML entities (e.g., &#x2705;, &check;)
        try:
            import html
            temp_decoded = html.unescape(decoded)
            if temp_decoded != decoded:
                decoded = temp_decoded
                changes_made = True
        except Exception as e:
            print(f"HTML decode error: {e}")
        
        if changes_made:
            self.text_area.delete(1.0, tk.END)
            self.text_area.insert(1.0, decoded)
            self.status_bar.config(text="Content decoded successfully!")
            messagebox.showinfo("Success", "Decoding complete! Check the result.")
        else:
            self.status_bar.config(text="No encoded content found")
            messagebox.showinfo("Info", "No URL or Unicode encoding detected.")
    
    def save_file(self):
        """Save the current content to the opened file"""
        if not self.current_file:
            self.save_as_file()
            return
        
        try:
            content = self.text_area.get(1.0, tk.END)
            with open(self.current_file, 'w', encoding='utf-8') as f:
                f.write(content.rstrip('\n') + '\n')
            
            self.status_bar.config(text=f"Saved: {self.current_file}")
            messagebox.showinfo("Success", "File saved successfully!")
            
        except Exception as e:
            messagebox.showerror("Error", f"Failed to save file:\n{str(e)}")
    
    def save_as_file(self):
        """Save the current content to a new file"""
        filename = filedialog.asksaveasfilename(
            title="Save As",
            defaultextension=".md",
            filetypes=[
                ("Markdown files", "*.md"),
                ("Text files", "*.txt"),
                ("All files", "*.*")
            ]
        )
        
        if filename:
            try:
                content = self.text_area.get(1.0, tk.END)
                with open(filename, 'w', encoding='utf-8') as f:
                    f.write(content.rstrip('\n') + '\n')
                
                self.current_file = filename
                self.file_label.config(text=f"File: {os.path.basename(filename)}")
                self.status_bar.config(text=f"Saved: {filename}")
                messagebox.showinfo("Success", "File saved successfully!")
                
            except Exception as e:
                messagebox.showerror("Error", f"Failed to save file:\n{str(e)}")
    
    def revert_content(self):
        """Revert to original file content"""
        if not self.original_content:
            messagebox.showwarning("Warning", "No original content to revert to!")
            return
        
        if messagebox.askyesno("Confirm", "Revert to original content?"):
            self.text_area.delete(1.0, tk.END)
            self.text_area.insert(1.0, self.original_content)
            self.status_bar.config(text="Reverted to original content")


def main():
    root = tk.Tk()
    app = MarkdownDecoderApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
