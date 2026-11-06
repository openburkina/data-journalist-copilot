from app.config import MAX_LONGUEUR_QUESTION

# Ici on verifie que le corps n'est pas vide ou que la question n'est pas trop longue.

def controle_question(question):
    if not isinstance(question,str):
        raise ValueError("la question doit être du texte")
    question=question.strip() # .strip() ne marche qu'avec des string donc un nombre renverait attribute error converti en ValueError si y'avait pas le isinstance qui faisait le controle plus haut.
    if not question :
        raise ValueError("posez votre question")

    if len(question) > MAX_LONGUEUR_QUESTION :
        raise ValueError("la question est trop longue")

    return question

if __name__=="__main__":
    questions=["","  ","00  ","   Quel est le total ?  ",2004,['x'],"a" * 501]
    for question in questions:
        try:
            print(controle_question(question))
        except ValueError as e:
            print(e)