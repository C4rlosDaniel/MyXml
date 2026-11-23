(function () {
  'use strict';

  var form = document.querySelector('.login__formulario');
  if (!form) return;

  var campoEmail = document.getElementById('email');
  var campoSenha = document.getElementById('senha');
  var erroEmail = document.getElementById('email-erro');
  var errosenha = document.getElementById('senha-erro');
  var botao = form.querySelector('.btn');
  var textoBotao = botao.querySelector('.btn__texto');
  var botaoOlho = document.querySelector('.campo__olho');

  var MENSAGENS = {
    emailVazio: 'Informe seu e-mail.',
    emailInvalido: 'E-mail inválido.',
    senhaVazia: 'Informe sua senha.'
  };

  function emailEhValido(valor) {
    return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(valor.trim());
  }

  function mensagemDoEmail() {
    var valor = campoEmail.value.trim();
    if (!valor) return MENSAGENS.emailVazio;
    if (!emailEhValido(valor)) return MENSAGENS.emailInvalido;
    return '';
  }

  function mensagemDaSenha() {
    return campoSenha.value.length > 0 ? '' : MENSAGENS.senhaVazia;
  }

  function aplicarErro(input, area, mensagem) {
    if (mensagem) {
      area.textContent = mensagem;
      input.setAttribute('aria-invalid', 'true');
    } else {
      area.textContent = '';
      input.setAttribute('aria-invalid', 'false');
    }
    return !mensagem;
  }

  function validarEmail() {
    return aplicarErro(campoEmail, erroEmail, mensagemDoEmail());
  }

  function validarSenha() {
    return aplicarErro(campoSenha, errosenha, mensagemDaSenha());
  }

  function validarFormulario() {
    var emailOk = validarEmail();
    var senhaOk = validarSenha();

    if (!emailOk) {
      campoEmail.focus();
    } else if (!senhaOk) {
      campoSenha.focus();
    }

    return emailOk && senhaOk;
  }

  campoEmail.addEventListener('input', function () {
    if (campoEmail.getAttribute('aria-invalid') === 'true') validarEmail();
  });

  campoSenha.addEventListener('input', function () {
    if (campoSenha.getAttribute('aria-invalid') === 'true') validarSenha();
  });

  botaoOlho.addEventListener('click', function () {
    var mostrar = campoSenha.type === 'password';
    campoSenha.type = mostrar ? 'text' : 'password';
    botaoOlho.classList.toggle('is-visible', mostrar);
    botaoOlho.setAttribute('aria-label', mostrar ? 'Ocultar senha' : 'Mostrar senha');
  });

  function enviarLogin(email, senha) {
    // TODO: integrar com a API de autenticação
    return new Promise(function (resolve) {
      window.setTimeout(function () {
        resolve({ email: email, senha: senha });
      }, 700);
    });
  }

  form.addEventListener('submit', function (event) {
    event.preventDefault();

    if (!validarFormulario()) return;

    botao.disabled = true;
    botao.classList.add('is-loading');
    botao.setAttribute('aria-busy', 'true');
    textoBotao.textContent = 'Entrando…';

    enviarLogin(campoEmail.value.trim(), campoSenha.value)
      .catch(function () {
        // A função de envio é apenas um placeholder; nada é exibido ao usuário.
      })
      .then(function () {
        botao.disabled = false;
        botao.classList.remove('is-loading');
        botao.removeAttribute('aria-busy');
        textoBotao.textContent = 'Entrar';
      });
  });
})();
