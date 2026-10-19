// Campo para tokens y API keys. NO es type="password": Chrome y los gestores de contrasenas ofrecen guardar
// cualquier campo password, y estos datos no son contrasenas de nadie. Es un campo de texto enmascarado con CSS
// (-webkit-text-security) y con las marcas que los gestores respetan para ignorarlo.
// `visible` muestra el texto (boton Mostrar/Ocultar). El resto de props pasan tal cual al <input>.
export default function CampoSecreto({ visible = false, style, ...props }) {
  return (
    <input
      {...props}
      type="text"
      autoComplete="off"
      autoCorrect="off"
      autoCapitalize="off"
      spellCheck={false}
      data-lpignore="true"
      data-1p-ignore="true"
      data-bwignore="true"
      data-form-type="other"
      style={{ WebkitTextSecurity: visible ? 'none' : 'disc', ...style }}
    />
  )
}
