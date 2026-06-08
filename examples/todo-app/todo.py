import customtkinter as ctk
from tkinter import messagebox


class TodoApp(ctk.CTk):
    def __init__(self) -> None:
        super().__init__()
        self.title("Todo List App")
        self.geometry("420x520")
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")

        self.tasks: list[dict[str, object]] = []
        self.selected_index = -1
        self.task_buttons: list[ctk.CTkButton] = []

        self.create_widgets()

    def create_widgets(self) -> None:
        self.task_entry = ctk.CTkEntry(self, placeholder_text="Add a task...", width=320)
        self.task_entry.pack(pady=(16, 8))
        self.task_entry.bind("<Return>", lambda _e: self.add_task())

        btn_row = ctk.CTkFrame(self, fg_color="transparent")
        btn_row.pack(pady=4)

        self.add_button = ctk.CTkButton(btn_row, text="Add", width=95, command=self.add_task)
        self.add_button.pack(side="left", padx=4)

        self.delete_button = ctk.CTkButton(btn_row, text="Delete", width=95, command=self.delete_task)
        self.delete_button.pack(side="left", padx=4)

        self.mark_complete_button = ctk.CTkButton(
            btn_row, text="Mark Complete", width=120, command=self.mark_complete
        )
        self.mark_complete_button.pack(side="left", padx=4)

        self.task_frame = ctk.CTkScrollableFrame(self, width=360, height=320, label_text="Tasks")
        self.task_frame.pack(pady=12, padx=16, fill="both", expand=True)

        self.status_label = ctk.CTkLabel(self, text="Select a task, then delete or complete it.")
        self.status_label.pack(pady=(0, 12))

    def add_task(self) -> None:
        task = self.task_entry.get().strip()
        if not task:
            messagebox.showwarning("Warning", "Task cannot be empty.")
            return
        self.tasks.append({"text": task, "done": False})
        self.task_entry.delete(0, "end")
        self.update_task_list()

    def delete_task(self) -> None:
        if self.selected_index < 0 or self.selected_index >= len(self.tasks):
            messagebox.showwarning("Warning", "No task selected to delete.")
            return
        del self.tasks[self.selected_index]
        self.selected_index = -1
        self.update_task_list()

    def mark_complete(self) -> None:
        if self.selected_index < 0 or self.selected_index >= len(self.tasks):
            messagebox.showwarning("Warning", "No task selected to mark complete.")
            return
        self.tasks[self.selected_index]["done"] = True
        self.update_task_list()

    def select_task(self, index: int) -> None:
        self.selected_index = index
        self.update_task_list()

    def update_task_list(self) -> None:
        for btn in self.task_buttons:
            btn.destroy()
        self.task_buttons.clear()

        for i, task in enumerate(self.tasks):
            text = str(task["text"])
            if task["done"]:
                text = f"✓ {text}"
            fg = "#2d6a4f" if i == self.selected_index else ("#1f538d" if task["done"] else "#343638")
            btn = ctk.CTkButton(
                self.task_frame,
                text=text,
                anchor="w",
                fg_color=fg,
                command=lambda idx=i: self.select_task(idx),
            )
            btn.pack(fill="x", pady=3)
            self.task_buttons.append(btn)

        if self.tasks:
            sel = self.selected_index if 0 <= self.selected_index < len(self.tasks) else 0
            self.status_label.configure(text=f"Selected: {self.tasks[sel]['text']}")
        else:
            self.selected_index = -1
            self.status_label.configure(text="No tasks yet — add one above.")


def main() -> None:
    app = TodoApp()
    app.mainloop()


if __name__ == "__main__":
    main()
