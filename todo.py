import customtkinter as ctk
from tkinter import messagebox


class TodoApp(ctk.CTk):
    def __init__(self) -> None:
        super().__init__()
        self.title("Todo List")
        self.geometry("420x520")
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")
        self.tasks: list[dict[str, object]] = []
        self.selected_index = -1
        self.task_buttons: list[ctk.CTkButton] = []
        self._build()

    def _build(self) -> None:
        self.entry = ctk.CTkEntry(self, placeholder_text="Add a task...", width=320)
        self.entry.pack(pady=(16, 8))
        self.entry.bind("<Return>", lambda _e: self.add_task())
        row = ctk.CTkFrame(self, fg_color="transparent")
        row.pack(pady=4)
        ctk.CTkButton(row, text="Add", width=95, command=self.add_task).pack(side="left", padx=4)
        ctk.CTkButton(row, text="Delete", width=95, command=self.delete_task).pack(side="left", padx=4)
        ctk.CTkButton(row, text="Complete", width=100, command=self.complete_task).pack(side="left", padx=4)
        self.list_frame = ctk.CTkScrollableFrame(self, width=360, height=320, label_text="Tasks")
        self.list_frame.pack(pady=12, padx=16, fill="both", expand=True)
        self.status = ctk.CTkLabel(self, text="Click a task to select it.")
        self.status.pack(pady=(0, 12))

    def add_task(self) -> None:
        text = self.entry.get().strip()
        if not text:
            messagebox.showwarning("Todo", "Enter a task first.")
            return
        self.tasks.append({"text": text, "done": False})
        self.entry.delete(0, "end")
        self._refresh()

    def delete_task(self) -> None:
        if self.selected_index < 0:
            messagebox.showwarning("Todo", "Select a task first.")
            return
        del self.tasks[self.selected_index]
        self.selected_index = -1
        self._refresh()

    def complete_task(self) -> None:
        if self.selected_index < 0:
            messagebox.showwarning("Todo", "Select a task first.")
            return
        self.tasks[self.selected_index]["done"] = True
        self._refresh()

    def select(self, index: int) -> None:
        self.selected_index = index
        self._refresh()

    def _refresh(self) -> None:
        for btn in self.task_buttons:
            btn.destroy()
        self.task_buttons.clear()
        for i, task in enumerate(self.tasks):
            label = str(task["text"])
            if task["done"]:
                label = f"✓ {label}"
            color = "#2d6a4f" if i == self.selected_index else "#343638"
            btn = ctk.CTkButton(
                self.list_frame, text=label, anchor="w", fg_color=color,
                command=lambda idx=i: self.select(idx),
            )
            btn.pack(fill="x", pady=3)
            self.task_buttons.append(btn)
        if self.tasks and 0 <= self.selected_index < len(self.tasks):
            self.status.configure(text=f"Selected: {self.tasks[self.selected_index]['text']}")
        elif not self.tasks:
            self.selected_index = -1
            self.status.configure(text="No tasks yet.")


def main() -> None:
    TodoApp().mainloop()


if __name__ == "__main__":
    main()
