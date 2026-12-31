"""Write data/disputes.csv: synthetic card disputes, with no real customers.

Each scenario is a distinct problem. All variants of a scenario stay in the same
split, so the test set contains only problems that the model has never seen.
Splitting row by row would leak near-duplicates and inflate the metrics.
"""

import csv
import random
from pathlib import Path

SCENARIOS = {
    "fraud": [
        ("I see an online purchase that I never made", "There is a card payment on my statement that I did not make"),
        ("My card was stolen and someone used it at a shop", "Wallet stolen yesterday and the thief is spending on my card"),
        ("Several small payments that I do not recognise appeared overnight", "Many unknown transactions were charged while I was asleep"),
        ("Someone took cash from my account but the card was with me all day", "Cash was withdrawn in another city and it was not me"),
        ("I gave my card details to a fake bank caller and money is gone", "A caller pretended to be the bank and then used my card"),
        ("A foreign website charged my card and I have never heard of it", "Unknown overseas merchant took money and I did not authorise it"),
        ("I think my card was cloned at a petrol station", "A copy of my card seems to be in use, I still have the original"),
        ("I got a one time code that I did not ask for and then a payment went through", "A payment was approved with a code that I never entered"),
        ("Somebody added my card to their phone wallet", "My card is registered on a mobile wallet that is not mine"),
        ("I clicked a parcel delivery link and now there are strange payments", "After I filled in a phishing page my card was charged by strangers"),
        ("My lost card was used after I reported it", "The card I lost last week shows new purchases that are not mine"),
        ("Gift cards were bought with my card without my permission", "Someone bought game credits on my card and I did not approve it"),
        ("My details were changed and a new card was sent to another address", "Somebody took over my card account and ordered a replacement card"),
        ("Unauthorised contactless payments after I lost my purse", "Tap payments that are not mine since my bag was snatched"),
        ("The payment is from a country I have never visited", "Hotel booking abroad on my card, I never travelled there and did not book"),
    ],
    "merchant_dispute": [
        ("I ordered shoes online and they never arrived", "The seller took payment but the goods were not delivered"),
        ("The phone I bought is faulty and the shop refuses a refund", "Item stopped working and the store will not take it back"),
        ("I returned the dress but the shop has not refunded me", "The merchant agreed to a refund weeks ago and nothing has come"),
        ("The hotel charged me although I cancelled in time", "Booking was cancelled under the policy but the hotel kept the money"),
        ("The gym keeps charging my subscription after I cancelled", "Streaming service still bills me each month after cancellation"),
        ("The restaurant charged a higher amount than the bill", "The shop entered the wrong amount, my receipt shows less"),
        ("The shop charged me twice for the same purchase", "Duplicate payment at the supermarket for one basket"),
        ("The item is not as described on the website", "I received a fake product instead of the brand that I ordered"),
        ("The event was cancelled and the organiser does not refund tickets", "Concert did not happen and the ticket seller ignores me"),
        ("The airline cancelled the flight and will not return the fare", "Travel agency has not refunded the cancelled trip"),
        ("A free trial turned into a paid plan without notice", "The website enrolled me in a yearly plan after a trial order"),
        ("The contractor took a deposit and did not do the work", "I paid for a repair service that was never provided"),
        ("The seller sent the wrong size and does not answer", "Wrong item was delivered and the online store ignores my messages"),
        ("The car rental company added a damage charge that I do not accept", "Rental company billed extra cleaning costs that were not agreed"),
        ("I paid in cash but the merchant also charged my card", "The store took the card payment although I paid another way"),
    ],
    "atm_cash": [
        ("The ATM did not give the cash but my account was debited", "Machine showed an error, no money came out, balance went down"),
        ("The ATM gave less cash than I asked for", "Only part of the notes were dispensed by the cash machine"),
        ("The cash machine swallowed my card", "My card is stuck in the ATM at the branch"),
        ("I deposited cash at the machine and it is not in my account", "Cash deposit machine took my notes but no credit was posted"),
        ("The ATM debited me twice for one withdrawal", "One cash withdrawal appears two times from the same machine"),
        ("The machine pulled the notes back before I could take them", "ATM retracted the cash and the money was still deducted"),
        ("The power went off during my withdrawal at the ATM", "ATM went blank in the middle of a withdrawal and I got nothing"),
        ("The deposit machine counted my notes wrongly", "I put in more notes than the cash deposit machine recorded"),
        ("The ATM dispensed torn notes", "Damaged banknotes came out of the cash machine"),
        ("Withdrawal timed out and the money has not been returned", "ATM said transaction failed but the amount was taken from my balance"),
        ("Cash got jammed in the ATM slot", "The notes were stuck in the machine and I could not pull them out"),
        ("Another bank's ATM took the amount without giving money", "I used a different bank's cash machine and no notes came out"),
        ("The deposit machine rejected some notes and kept them", "Cash deposit was refused but the machine did not return all notes"),
        ("The ATM receipt shows a different amount from the cash I received", "Receipt from the cash machine does not match the notes"),
        ("The cardless cash withdrawal failed but I was debited", "I used a cash code at the ATM, nothing was dispensed and my balance dropped"),
    ],
    "fees_billing": [
        ("I was charged a late payment fee although I paid on time", "Late fee on my card bill but my payment was before the due date"),
        ("The annual fee was added although it was promised free", "Annual card fee appears on the statement and should be waived"),
        ("The interest on my statement looks too high", "Finance charge is calculated wrongly on my credit card bill"),
        ("A foreign currency fee was added to a local payment", "Why is there a currency conversion fee on my statement"),
        ("My credit card payment is not shown on the bill", "I settled the card balance but the statement still shows it as due"),
        ("The minimum payment on my statement is wrong", "The bill shows an incorrect minimum due and total balance"),
        ("I was billed an over limit fee but I stayed under my limit", "Over limit charge is not correct, my balance was below the limit"),
        ("Cash advance fee and interest were charged and nobody told me", "The bank added a cash advance charge that I want explained"),
        ("My instalment plan was billed as the full amount", "The easy payment plan is not applied and the full balance is due"),
        ("A card replacement fee was charged twice", "The bank billed me two times for a new card"),
        ("My reward points and cashback are missing from the statement", "Cashback for last month was not credited to my card bill"),
        ("SMS alert charges are added every month and I did not subscribe", "Monthly service charge for alerts should be removed from my bill"),
        ("The statement arrived after the due date and I got a penalty", "I never received my bill and was charged a late penalty"),
        ("The exchange rate used on my bill is not correct", "The bank converted my dollar purchase at a bad rate on the statement"),
        ("I closed my card but still get a bill with fees", "Fees keep being added to a card account that I closed"),
    ],
}

# More training cases for each team. These never enter the test split.
TRAINING_ONLY = {
    "fraud": [
        ("Strangers are spending on my card", "I did not make these purchases and I did not share my card"),
        ("My handbag was stolen with the card inside", "The card was taken from my car and is being used"),
        ("A fraudster has my card number and security code", "My card information was stolen from a website"),
        ("I received an alert for a payment that I did not make", "The bank sent me a message about a purchase that was not mine"),
        ("My relative's phone was hacked and my saved card was used", "My shopping account was hacked and the card inside it was used"),
        ("I never gave permission for this transaction", "The transaction was not authorised by me"),
        ("I do not recognise this transaction", "This payment is not mine and I did not authorise it"),
        ("Someone is using my card right now, please block it", "Please block my card, a stranger is making purchases"),
        ("A scammer convinced me to share my card number", "I was tricked by a fake message and my card was used"),
        ("Unknown subscriptions were started with my card details", "My card number was leaked and used on several websites"),
        ("My card is with me but it was used in another country", "Card used abroad while I was at home, this is not me"),
    ],
    "merchant_dispute": [
        ("The seller promised a refund and did not send it", "I am still waiting for a refund from the store"),
        ("The product is defective and the seller refuses to help", "The goods are of poor quality and different from the advert"),
        ("The company still renews my membership although I cancelled it", "I cancelled the service but the merchant keeps taking payments"),
        ("The shop billed the wrong price for my order", "The merchant overcharged me compared with the receipt"),
        ("My parcel is lost and the online shop does not respond", "The order was paid but never delivered by the store"),
        ("The travel company cancelled my booking and kept my payment", "The hotel did not provide the room that I booked"),
        ("The online store does not answer about my refund", "The merchant refuses to refund a cancelled order"),
        ("The furniture arrived broken and the seller will not replace it", "Goods came damaged and the shop rejects my complaint"),
        ("The shop charged me for an order that I cancelled", "My order was cancelled by the seller but the payment was kept"),
        ("The course that I paid for was never delivered", "The service provider closed and did not provide what I bought"),
        ("The taxi app charged more than the agreed price", "The merchant billed a different amount from the one that I accepted"),
    ],
    "atm_cash": [
        ("The ATM was out of order and still debited me", "The machine restarted and my withdrawal was lost"),
        ("The cash machine printed a receipt but gave no cash", "ATM slip says successful but I did not receive the notes"),
        ("My cash deposit was credited with the wrong amount", "The deposit machine credited less than I put in"),
        ("The ATM screen froze and my card came back without money", "Withdrawal was interrupted at the cash machine"),
        ("The branch ATM took my card and I need it back", "Card was retained by the machine after a wrong PIN"),
        ("My withdrawal was reversed only in part", "The failed cash withdrawal has not been reversed"),
        ("No cash came out of the ATM", "The cash machine did not dispense any notes"),
        ("My withdrawal failed but the balance is lower", "Money was deducted for a failed ATM withdrawal"),
        ("The cash deposit is missing from my balance", "I fed notes into the deposit machine and got no receipt"),
        ("The ATM kept my card after the withdrawal", "The machine did not return my card"),
        ("The ATM gave me one note less", "The cash from the machine was short"),
    ],
    "fees_billing": [
        ("There is an unexpected bank charge on my statement", "The bank added a fee that I do not agree with"),
        ("My credit card bill does not show my last payment", "The payment that I made to the card is missing"),
        ("The due date on my bill changed and I was charged a penalty", "The bank charged a penalty on my credit card"),
        ("I want a waiver of the yearly card fee", "The bank promised no yearly fee for this card"),
        ("My cashback was calculated wrongly", "The points on my statement are fewer than expected"),
        ("The conversion charge on my bill is too high", "The rate and conversion fee on the statement are not clear"),
        ("I do not understand the fees on my card bill", "Please explain the charges that the bank added to my statement"),
        ("Please reverse the late fee", "I want the annual fee removed"),
        ("Interest was charged although I paid the full balance", "The bill has interest even though I cleared the card"),
        ("My statement total does not add up", "The balance on my credit card bill is wrong"),
        ("The bank changed my interest rate without notice", "The fee is not in the tariff that the bank gave me"),
    ],
}

OPENINGS = ["", "Hello. ", "I need help. ", "Second time I write about this. ", "Urgent. "]
CLOSINGS = ["", " Please check.", " It happened this week.", " I am waiting for an answer.", " I have already called the bank."]


def rows():
    rng = random.Random(2026)
    number = 0
    for team, scenarios in SCENARIOS.items():
        for index, variants in enumerate(scenarios + TRAINING_ONLY[team]):
            split = "test" if index < len(scenarios) and index % 3 == 2 else "train"
            for text in variants:
                for _ in range(2):
                    number += 1
                    yield {
                        "dispute_id": f"SYN-{number:04d}",
                        "scenario": f"{team}-{index + 1:02d}",
                        "split": split,
                        "text": f"{rng.choice(OPENINGS)}{text}.{rng.choice(CLOSINGS)}",
                        "label": team,
                    }


def main():
    path = Path(__file__).with_name("disputes.csv")
    with path.open("w", newline="", encoding="utf-8") as output:
        writer = csv.DictWriter(output, ["dispute_id", "scenario", "split", "text", "label"], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows())
    print(f"Wrote {path}")


if __name__ == "__main__":
    main()
