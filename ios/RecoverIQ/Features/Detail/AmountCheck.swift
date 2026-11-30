import SwiftUI

/// "Are you entering the correct amount?" — asked before a payment is saved when the server's
/// payment-check says the same amount was already recorded on this case, or the amount equals /
/// is almost the case's ENR or TOS. The agent can still save. Never blocks if the check fails.
struct PaymentWarning: Codable, Hashable {
    var kind: String?
    var text: String?
}

struct PaymentCheck: Codable, Hashable {
    var warnings: [PaymentWarning]?
}

extension API {
    func paymentWarnings(id: Int, amount: Double) async -> [String] {
        guard amount > 0 else { return [] }
        do {
            let r: PaymentCheck = try await get("api/cases/\(id)/payment-check",
                                                query: ["amount": String(format: "%.2f", amount)])
            return (r.warnings ?? []).compactMap { $0.text }.filter { !$0.isEmpty }
        } catch {
            return []
        }
    }
}

@MainActor
final class AmountCheck: ObservableObject {
    @Published var warnings: [String] = []
    @Published var showing: Bool = false
    private var cont: CheckedContinuation<Bool, Never>?

    /// true = go ahead and save; false = the agent chose to correct the amount.
    func confirm(caseId: Int, amount: Double) async -> Bool {
        let w = await API.shared.paymentWarnings(id: caseId, amount: amount)
        if w.isEmpty { return true }
        return await withCheckedContinuation { (c: CheckedContinuation<Bool, Never>) in
            cont = c
            warnings = w
            showing = true
        }
    }

    func answer(_ ok: Bool) {
        showing = false
        let c = cont
        cont = nil
        c?.resume(returning: ok)
    }
}

extension View {
    func amountCheckAlert(_ check: AmountCheck) -> some View {
        alert("Are you entering the correct amount?",
              isPresented: Binding(get: { check.showing },
                                   set: { v in if !v && check.showing { check.answer(false) } })) {
            Button("Yes, save it") { check.answer(true) }
            Button("Correct the amount", role: .cancel) { check.answer(false) }
        } message: {
            Text(check.warnings.map { "• " + $0 }.joined(separator: "\n\n"))
        }
    }
}
