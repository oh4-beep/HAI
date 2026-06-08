import SwiftUI

@main
struct ListApp: App {
    var body: some Scene {
        WindowGroup {
            ItemListView()
        }
    }
}

struct Item: Identifiable {
    let id = UUID()
    let name: String
}

struct ItemListView: View {
    @State private var items: [Item] = [
        Item(name: "SwiftUI"),
        Item(name: "Combine"),
        Item(name: "Core Data"),
    ]

    var body: some View {
        NavigationStack {
            List(items) { item in
                Label(item.name, systemImage: "star.fill")
            }
            .navigationTitle("Topics")
        }
    }
}

#Preview {
    ItemListView()
}
