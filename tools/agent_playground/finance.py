"""Synthetic Spring chat data. No accounts, external requests, or mutable balances."""
from calendar import monthrange
from datetime import datetime, timedelta, timezone


def demo_finance(today=None):
    from app.modules.classifier.categories import CATEGORIES

    today = today or datetime.now(timezone(timedelta(hours=9))).date()
    start = today.replace(day=1)
    previous = (start - timedelta(days=1)).replace(day=1)
    end = today.replace(day=monthrange(today.year, today.month)[1])
    blocks = [
        dict(blockId=1, name="생활비", type="SPENDING", balance=326000, capacity=700000),
        dict(blockId=2, name="여행", type="GOAL", balance=740000, targetAmount=1200000),
        dict(blockId=3, name="비상금", type="GOAL", balance=1200000, targetAmount=2000000),
        dict(blockId=4, name="고정비", type="SPENDING", balance=184000, capacity=500000),
    ]
    categories = [dict(categoryId=100 + c.display_order, code=c.code, name=c.name,
                       categoryType=c.category_type) for c in CATEGORIES]
    refs = {c["code"]: {k: c[k] for k in ("categoryId", "code", "name")} for c in categories}
    transactions = []

    def spend(day, hour, merchant, code, amount, block=0):
        transactions.append(dict(
            transactionId=1000 + len(transactions), occurredAt=f"{day}T{hour}:00:00+09:00",
            direction="OUT", amount=amount, merchantOrPayee=merchant, accountType="CARD",
            category=refs[code], status="CONFIRMED",
            block={k: blocks[block][k] for k in ("blockId", "name")},
        ))

    # Keep daily totals, the existing goal, and the suggestion consistent with the ledger.
    for offset in range((today - previous).days + 1):
        day = previous + timedelta(days=offset)
        if day.weekday() < 5 or day == today:
            spend(day, "12", "초록식당", "FOOD", 9500)
        if day.weekday() in (0, 2, 4) or day == today:
            spend(day, "14", "구름커피", "CAFE", 4500)
        if day == today:
            continue
        if day.weekday() == 5:
            spend(day, "18", "주말피자", "DELIVERY_DINING", 24000)
        if day.weekday() in (1, 3):
            spend(day, "09", "도시교통", "TRANSPORT", 3200)
        if day.day == 10:
            spend(day, "10", "모바일통신", "TELECOM", 49000, block=3)

    def amounts(code, *, current):
        return [t["amount"] for t in transactions if t["category"]["code"] == code
                and (t["occurredAt"][:10] >= start.isoformat()) == current]

    coffee = amounts("CAFE", current=True)
    last_coffee = amounts("CAFE", current=False)
    delivery = amounts("DELIVERY_DINING", current=False)
    target = 60000
    return dict(
        blocks=blocks, waitingFunds=[dict(waitingFundId=11, label="보너스", amount=150000)],
        dailyGuide=dict(blockId=1, blockName="생활비", todayAvailable=30000,
                        todaySpent=14000, todayRemaining=16000),
        categories=categories, transactions=transactions,
        transactionCoverage={"from": previous.isoformat(), "to": today.isoformat(), "complete": True},
        savingGoals=[dict(savingGoalId=21, category=refs["CAFE"], status="ACTIVE",
                          startDate=start.isoformat(), endDate=end.isoformat(), daysLeft=(end-today).days,
                          lastMonthAmount=sum(last_coffee), lastMonthCount=len(last_coffee),
                          targetAmount=target, spentAmount=sum(coffee), spentCount=len(coffee),
                          progressRate=round(sum(coffee) * 100 / target, 1),
                          linkedBlock=dict(blockId=2, name="여행"))],
        savingSuggestions=[dict(suggestionId=31, category=refs["DELIVERY_DINING"], status="PENDING",
                                reason="REPEATED", reasonLabel="지난달 반복된 주말 배달",
                                action="한 달에 한 번은 집에서 요리하기", baseAmount=sum(delivery),
                                expectedSaving=24000)],
    )
