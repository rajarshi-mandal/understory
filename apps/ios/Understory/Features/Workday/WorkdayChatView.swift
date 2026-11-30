import PhotosUI
import SwiftUI

struct WorkdayChatView: View {
    @Environment(AppServices.self) private var services
    @Environment(\.dismiss) private var dismiss
    @Environment(\.scenePhase) private var scenePhase

    private var live: LiveStore { services.live }

    var body: some View {
        NavigationStack {
            Group {
                if let session = live.session {
                    thread(session)
                } else {
                    ContentUnavailableView("No workday", systemImage: "bubble.left.and.bubble.right",
                                           description: Text("Join a workday to message its leader."))
                }
            }
            .background(Color.canvas)
            .navigationTitle(live.name(of: live.session?.leaderID))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .principal) {
                    VStack(spacing: 0) {
                        Text(live.name(of: live.session?.leaderID)).font(.headline)
                        Text("Lead Steward").font(.caption2).foregroundStyle(.secondary)
                    }
                }
                ToolbarItem(placement: .confirmationAction) {
                    Button("Done", systemImage: "checkmark") { dismiss() }
                }
                if live.isSharingLocation {
                    ToolbarItem(placement: .topBarLeading) { SharingIndicator() }
                }
            }
        }
        .onAppear {
            live.isChatVisible = true
            live.markThreadRead()
        }
        .onDisappear { live.isChatVisible = false }
        .onChange(of: scenePhase) { _, phase in
            live.isChatVisible = phase == .active
            if phase == .active { live.markThreadRead() }
        }
    }

    private func thread(_ session: LiveStore.Session) -> some View {
        ScrollViewReader { proxy in
            ScrollView {
                LazyVStack(spacing: 10) {
                    if session.isPractice {
                        Label("This is a practice workday, so the lead steward’s replies are pretend.", systemImage: "figure.walk.motion")
                            .font(.caption)
                            .foregroundStyle(.secondary)
                            .padding(.top, 8)
                    }
                    ForEach(session.thread) { message in
                        MessageBubble(message: message, isMine: message.fromID == session.volunteerID,
                                      leaderID: session.leaderID, leaderName: live.name(of: session.leaderID),
                                      isPractice: session.isPractice, time: Format.clock(session.workday.onWorkdayClock(message.at)))
                            .id(message.id)
                    }
                    let sent = Set(session.thread.map(\.id))
                    ForEach(session.pendingMessages.filter { !sent.contains($0.id) }) { pending in
                        PendingBubble(pending: pending)
                            .id("pending-\(pending.id)")
                    }
                    Color.clear.frame(height: 1).id("bottom")
                }
                .padding(.horizontal, 14)
                .padding(.vertical, 8)
            }
            .scrollDismissesKeyboard(.interactively)
            .defaultScrollAnchor(.bottom)
            .onChange(of: session.thread.count + session.pendingMessages.count) {
                withAnimation(.snappy) { proxy.scrollTo("bottom", anchor: .bottom) }
                live.markThreadRead()
            }
            .safeAreaInset(edge: .bottom) {
                if session.workday.status == .done {
                    Label("This workday has ended, so its messages are closed.", systemImage: "lock")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                        .padding(14)
                        .glassEffect(.regular, in: .capsule)
                        .padding(.bottom, 8)
                } else {
                    Composer()
                }
            }
        }
    }
}

private struct MessageBubble: View {
    let message: WorkdayMessage
    let isMine: Bool
    let leaderID: String?
    let leaderName: String
    let isPractice: Bool
    let time: String

    var body: some View {
        HStack {
            if isMine { Spacer(minLength: 48) }
            VStack(alignment: isMine ? .trailing : .leading, spacing: 4) {
                let showsKind = message.kind != .text && message.body != message.kind.title
                if !isMine, message.fromID == leaderID {
                    Text("\(leaderName) (Lead Steward)")
                        .font(.caption.weight(.bold))
                }
                if showsKind || message.isDemo {
                    HStack(spacing: 6) {
                        if showsKind { KindTag(kind: message.kind) }
                        if message.isDemo { TagPill(title: isPractice ? "Practice" : "Demo replay", symbol: "play.circle") }
                    }
                }
                VStack(alignment: .leading, spacing: 8) {
                    if let photoID = message.photoID {
                        MessagePhoto(photoID: photoID)
                    }
                    if !message.body.isEmpty {
                        if message.kind != .text, message.body == message.kind.title {
                            Label(message.body, systemImage: message.kind.symbol)
                                .font(.body.weight(.semibold))
                                .foregroundStyle(isMine ? .white : message.kind.color)
                        } else {
                            Text(message.body)
                                .font(.body)
                                .foregroundStyle(isMine ? .white : .primary)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                    }
                    if message.coordinate != nil {
                        Label("Location attached", systemImage: "mappin.and.ellipse")
                            .font(.caption2.weight(.semibold))
                            .foregroundStyle(isMine ? .white.opacity(0.85) : .secondary)
                    }
                }
                .padding(.horizontal, 13)
                .padding(.vertical, 9)
                .background(isMine ? AnyShapeStyle(Color.accent) : AnyShapeStyle(Color.card), in: .rect(cornerRadius: 18))
                HStack(spacing: 4) {
                    Text(time)
                    if isMine, let leaderID, message.readBy.contains(leaderID) {
                        Text("(read)")
                    }
                }
                .font(.caption2)
                .foregroundStyle(.tertiary)
            }
            if !isMine { Spacer(minLength: 48) }
        }
        .accessibilityElement(children: .combine)
    }
}

private struct PendingBubble: View {
    let pending: LiveStore.PendingMessage
    @Environment(AppServices.self) private var services

    var body: some View {
        HStack {
            Spacer(minLength: 48)
            VStack(alignment: .trailing, spacing: 4) {
                if pending.draft.kind != .text { KindTag(kind: pending.draft.kind) }
                VStack(alignment: .leading, spacing: 8) {
                    if let photoID = pending.draft.photoID {
                        MessagePhoto(photoID: photoID)
                    }
                    if !pending.draft.body.isEmpty {
                        Text(pending.draft.body).foregroundStyle(.white)
                    }
                }
                .padding(.horizontal, 13)
                .padding(.vertical, 9)
                .background(Color.accent.opacity(0.6), in: .rect(cornerRadius: 18))
                if pending.failed {
                    HStack(spacing: 10) {
                        Text("Not sent").foregroundStyle(Palette.burningBush)
                        Button("Retry") { services.live.retry(pending) }
                        Button("Delete", role: .destructive) { services.live.discard(pending) }
                    }
                    .font(.caption2.weight(.semibold))
                } else {
                    Label("Sending", systemImage: "clock")
                        .font(.caption2)
                        .foregroundStyle(.tertiary)
                }
            }
        }
    }
}

private struct KindTag: View {
    let kind: WorkdayMessage.Kind

    var body: some View {
        Label(kind.title, systemImage: kind.symbol)
            .font(.caption2.weight(.bold))
            .padding(.horizontal, 8)
            .padding(.vertical, 3)
            .foregroundStyle(kind.color.mix(with: .primary, by: 0.3))
            .background(kind.color.opacity(0.16), in: .capsule)
    }
}

extension WorkdayMessage.Kind {
    var title: String {
        switch self {
        case .help: "Need help"
        case .found: "Found something"
        case .status: "Running late"
        case .text: "Message"
        }
    }

    var symbol: String {
        switch self {
        case .help: "hand.raised.fill"
        case .found: "binoculars.fill"
        case .status: "clock.fill"
        case .text: "text.bubble"
        }
    }

    var color: Color {
        switch self {
        case .help: Palette.burningBush
        case .found: Palette.bittersweet
        case .status: Palette.inspect
        case .text: Color.accent
        }
    }
}

private struct MessagePhoto: View {
    let photoID: String
    @Environment(AppServices.self) private var services
    @State private var image: CGImage?

    var body: some View {
        ZStack {
            RoundedRectangle(cornerRadius: 12, style: .continuous).fill(.secondary.opacity(0.15))
            if let image {
                Image(decorative: image, scale: 1).resizable().scaledToFill()
            } else {
                ProgressView()
            }
        }
        .frame(width: 200, height: 150)
        .clipShape(.rect(cornerRadius: 12, style: .continuous))
        .task(id: photoID) {
            guard image == nil, let data = await services.live.photo(id: photoID) else { return }
            image = await ImageDecoding.decode(data, maxPixelSize: 600)
        }
    }
}

private struct Composer: View {
    @Environment(AppServices.self) private var services
    @State private var text = ""
    @State private var photo: Data?
    @State private var preview: CGImage?
    @State private var includeLocation = true
    @State private var isCapturing = false
    @State private var libraryItem: PhotosPickerItem?
    @State private var sentCount = 0
    @FocusState private var isFocused: Bool

    private let quickKinds: [WorkdayMessage.Kind] = [.help, .found, .status]

    var body: some View {
        VStack(spacing: 10) {
            HStack(spacing: 8) {
                ForEach(quickKinds, id: \.self) { kind in
                    Button {
                        send(kind)
                    } label: {
                        VStack(spacing: 3) {
                            Image(systemName: kind.symbol)
                                .font(.body)
                            Text(kind.title)
                                .font(.caption2.weight(.semibold))
                                .multilineTextAlignment(.center)
                                .lineLimit(2)
                                .minimumScaleFactor(0.85)
                        }
                        .frame(maxWidth: .infinity, maxHeight: .infinity)
                        .padding(.vertical, 4)
                    }
                    .buttonStyle(.glass)
                    .buttonBorderShape(.roundedRectangle(radius: 16))
                    .tint(kind.color)
                    .accessibilityHint("Sends right away, with anything you typed or attached")
                }
            }
            .fixedSize(horizontal: false, vertical: true)
            if let preview {
                HStack {
                    Image(decorative: preview, scale: 1)
                        .resizable()
                        .scaledToFill()
                        .frame(width: 64, height: 64)
                        .clipShape(.rect(cornerRadius: 12))
                        .overlay(alignment: .topTrailing) {
                            Button("Remove photo", systemImage: "xmark.circle.fill") {
                                photo = nil
                                self.preview = nil
                            }
                            .labelStyle(.iconOnly)
                            .foregroundStyle(.white, .black.opacity(0.55))
                            .offset(x: 6, y: -6)
                        }
                    Spacer()
                }
            }
            HStack(alignment: .bottom, spacing: 8) {
                Menu {
                    Button("Take photo", systemImage: "camera") { isCapturing = true }
                    PhotosPicker(selection: $libraryItem, matching: .images) {
                        Label("Choose photo", systemImage: "photo.on.rectangle")
                    }
                } label: {
                    Image(systemName: "camera.fill")
                        .font(.body)
                        .frame(width: 26, height: 26)
                }
                .buttonStyle(.glass)
                .buttonBorderShape(.circle)
                .accessibilityLabel("Attach a photo")
                TextField("Message the leader", text: $text, axis: .vertical)
                    .lineLimit(1...4)
                    .focused($isFocused)
                    .padding(.horizontal, 12)
                    .padding(.vertical, 9)
                    .background(.background.opacity(0.6), in: .rect(cornerRadius: 20))
                Button {
                    send(.text)
                } label: {
                    Image(systemName: "arrow.up")
                        .font(.body.weight(.bold))
                        .frame(width: 26, height: 26)
                }
                .buttonStyle(.glassProminent)
                .buttonBorderShape(.circle)
                .disabled(text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty && photo == nil)
                .accessibilityLabel("Send")
            }
            Button {
                includeLocation.toggle()
            } label: {
                Label(includeLocation ? "Your position goes with the message, to the leader only." : "Location isn’t attached. Tap to attach it.",
                      systemImage: includeLocation ? "location.fill" : "location.slash")
                    .font(.caption2)
                    .foregroundStyle(includeLocation ? Color.accent : .secondary)
                    .frame(maxWidth: .infinity, alignment: .leading)
            }
            .buttonStyle(.plain)
            .accessibilityHint("Turns attaching your location on or off")
        }
        .padding(12)
        .glassEffect(.regular, in: .rect(cornerRadius: 26))
        .padding(.horizontal, 10)
        .padding(.bottom, 6)
        .sensoryFeedback(.success, trigger: sentCount)
        .sheet(isPresented: $isCapturing) {
            MessagePhotoCapture { data in attach(data) }
        }
        .onChange(of: libraryItem) { _, item in
            guard let item else { return }
            Task {
                if let data = try? await item.loadTransferable(type: Data.self) { attach(data) }
                libraryItem = nil
            }
        }
    }

    private func attach(_ data: Data) {
        Task {
            guard let jpeg = await Self.normalized(data) else { return }
            photo = jpeg
            preview = await ImageDecoding.decode(jpeg, maxPixelSize: 300)
        }
    }

    @concurrent
    private static func normalized(_ data: Data) async -> Data? {
        ImageDecoding.jpeg(from: data)
    }

    private func send(_ kind: WorkdayMessage.Kind) {
        let typed = text.trimmingCharacters(in: .whitespacesAndNewlines)
        let body = typed.isEmpty && kind != .text ? kind.title : typed
        services.live.send(kind: kind, body: body, photo: photo, includeLocation: includeLocation)
        text = ""
        photo = nil
        preview = nil
        isFocused = false
        sentCount += 1
    }
}
